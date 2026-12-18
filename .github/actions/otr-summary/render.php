<?php

declare(strict_types=1);

namespace PhpLatestBuilds\OtrSummary;

use FilesystemIterator;
use RecursiveCallbackFilterIterator;
use RecursiveDirectoryIterator;
use RecursiveIteratorIterator;
use RuntimeException;

require __DIR__ . '/OpenTestReport.php';
require __DIR__ . '/MarkdownSummary.php';

/** @return list<string> */
function matchingPaths(string $pattern): array
{
    if (!str_contains($pattern, '**/')) {
        return glob($pattern) ?: [];
    }

    [$prefix, $suffix] = explode('**/', $pattern, 2);
    $matches = [];
    foreach (glob($prefix === '' ? '.' : $prefix, GLOB_ONLYDIR) ?: [] as $directory) {
        array_push($matches, ...matchingPaths(rtrim($directory, '/') . '/' . $suffix));
        $subdirectories = new RecursiveCallbackFilterIterator(
            new RecursiveDirectoryIterator($directory, FilesystemIterator::SKIP_DOTS),
            static fn ($entry): bool => $entry->isDir() && !$entry->isLink()
                && !str_starts_with($entry->getFilename(), '.'),
        );
        foreach (new RecursiveIteratorIterator($subdirectories, RecursiveIteratorIterator::SELF_FIRST) as $entry) {
            array_push($matches, ...matchingPaths($entry->getPathname() . '/' . $suffix));
        }
    }

    return $matches;
}

/** @param list<array{name: string, report: OpenTestReport}> $reports */
function writeCsv(string $path, array $reports): void
{
    $directory = dirname($path);
    if (!is_dir($directory) && !mkdir($directory, 0777, true) && !is_dir($directory)) {
        throw new RuntimeException("Cannot create CSV directory: $directory");
    }

    $stream = fopen($path, 'wb');
    if ($stream === false) {
        throw new RuntimeException("Cannot open CSV: $path");
    }

    try {
        $writeRow = static function (array $row) use ($stream, $path): void {
            if (fputcsv($stream, $row, escape: '', eol: "\r\n") === false) {
                throw new RuntimeException("Cannot write CSV: $path");
            }
        };

        $writeRow(['report', 'test', 'status', 'seconds']);
        foreach ($reports as ['name' => $name, 'report' => $report]) {
            foreach ($report->tests as $test) {
                $writeRow([
                    $name,
                    $test->name,
                    $test->status,
                    sprintf('%.6F', $test->microseconds / 1_000_000),
                ]);
            }
        }
    } finally {
        fclose($stream);
    }
}

if ($argc < 2 || ($argc !== 2 && ($argc !== 4 || $argv[2] !== '--csv-path'))) {
    fwrite(STDERR, "Usage: php render.php <report-path-or-glob> [--csv-path <file>]\n");
    exit(2);
}

if (!extension_loaded('dom')) {
    fwrite(STDERR, "The PHP DOM extension is required to read OTR reports.\n");
    exit(2);
}

$paths = array_values(array_filter(array_unique(matchingPaths($argv[1])), 'is_file'));
sort($paths, SORT_STRING);
$reports = (new MarkdownSummary)->render($paths);
$csvPath = $argv[3] ?? '';

if ($csvPath !== '' && $reports !== []) {
    if (strpbrk($csvPath, "\r\n") !== false) {
        fwrite(STDERR, "The CSV path must be a single line.\n");
        exit(2);
    }

    writeCsv($csvPath, $reports);
    $output = getenv('GITHUB_OUTPUT');
    if ($output !== false && file_put_contents($output, "csv-path=$csvPath\n", FILE_APPEND) === false) {
        throw new RuntimeException("Cannot write to GITHUB_OUTPUT");
    }
}
