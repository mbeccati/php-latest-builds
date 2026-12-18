<?php

declare(strict_types=1);

namespace PhpLatestBuilds\OtrSummary;

use InvalidArgumentException;
use RuntimeException;

final class MarkdownSummary
{
    private const ICONS = [
        'SUCCESSFUL' => '✅',
        'FAILED' => '❌',
        'ERRORED' => '💥',
        'SKIPPED' => '⏭️',
        'ABORTED' => '🛑',
    ];
    private const DEFECTS = ['FAILED', 'ERRORED', 'ABORTED'];
    private const DEFECT_LIMIT = 20;
    private const SLOW_LIMIT = 10;

    /**
     * @param list<string> $paths
     * @return list<array{name: string, report: OpenTestReport}>
     */
    public function render(array $paths): array
    {
        echo "## PHPUnit Open Test Report\n\n";
        if ($paths === []) {
            echo "No PHPUnit OTR logs matched. Runners without OTR support may have published JUnit results.\n";

            return [];
        }

        echo "| Report | Result | ⏱️ Time | ✅ Passed | ❌ Failed | 💥 Errors | ⏭️ Skipped | 🛑 Aborted |\n";
        echo "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |\n";

        $reports = [];
        foreach ($paths as $path) {
            $name = pathinfo($path, PATHINFO_FILENAME);
            if (str_starts_with($name, 'otr-')) {
                $name = substr($name, 4);
            }

            $label = self::cell($name);
            try {
                $report = OpenTestReport::read($path);
            } catch (RuntimeException | InvalidArgumentException) {
                echo "| $label | ⚠️ Unreadable log | — | — | — | — | — | — |\n";
                continue;
            }

            $counts = array_fill_keys(array_keys(self::ICONS), 0);
            foreach ($report->tests as $test) {
                if (isset($counts[$test->status])) {
                    ++$counts[$test->status];
                }
            }

            $result = self::result($counts, $report);
            $time = self::time($report->microseconds);
            $cells = implode(' | ', $counts);
            echo "| $label | $result | $time | $cells |\n";

            $reports[] = ['name' => $name, 'report' => $report];
        }

        foreach ($reports as ['name' => $name, 'report' => $report]) {
            $this->renderDetails($name, $report->tests);
        }

        return $reports;
    }

    /** @param array<string, int> $counts */
    private static function result(array $counts, OpenTestReport $report): string
    {
        return match (true) {
            !$report->completed => '🛑 Incomplete',
            $counts['FAILED'] > 0, $counts['ERRORED'] > 0,
            $report->exitCode !== null && $report->exitCode !== '0' => '❌ Failed',
            $counts['SUCCESSFUL'] > 0 => '✅ Passed',
            $counts['SKIPPED'] > 0 => '⏭️ Skipped',
            default => '⚪ No tests',
        };
    }

    /** @param list<TestResult> $tests */
    private function renderDetails(string $name, array $tests): void
    {
        if ($tests === []) {
            return;
        }

        $defects = [];
        $others = [];
        foreach ($tests as $test) {
            if (in_array($test->status, self::DEFECTS, true)) {
                $defects[] = $test;
            } else {
                $others[] = $test;
            }
        }

        usort($others, static fn (TestResult $left, TestResult $right): int => $right->microseconds <=> $left->microseconds);
        $slowest = array_slice($others, 0, self::SLOW_LIMIT);
        $shownDefects = array_slice($defects, 0, self::DEFECT_LIMIT);
        $label = self::escape($name);
        $defectCount = count($defects);
        echo "\n<details>\n<summary>$label · $defectCount defects</summary>\n\n";

        $this->renderTestTable(sprintf('Defects (%d of %d)', count($shownDefects), $defectCount), $shownDefects);
        $this->renderTestTable(sprintf('Slowest other tests (%d)', count($slowest)), $slowest);

        echo "\n</details>\n";
    }

    /** @param list<TestResult> $tests */
    private function renderTestTable(string $title, array $tests): void
    {
        if ($tests === []) {
            return;
        }

        echo "\n**$title**\n\n";
        echo "| Test | Result | Time | Detail |\n";
        echo "| --- | --- | ---: | --- |\n";
        foreach ($tests as $test) {
            $icon = self::ICONS[$test->status] ?? '⚪';
            $status = self::cell($test->status);
            $name = self::cell($test->name, 300);
            $detail = self::cell($test->detail, 300);
            $time = self::time($test->microseconds);
            echo "| <code>$name</code> | $icon $status | $time | $detail |\n";
        }
    }

    private static function cell(string $value, ?int $limit = null): string
    {
        $value = trim(preg_replace('/\s+/u', ' ', $value) ?? $value);
        if ($limit !== null) {
            preg_match('/^.{0,' . $limit . '}/us', $value, $match);
            $value = $match[0] ?? $value;
        }

        return str_replace('|', '&#124;', self::escape($value));
    }

    private static function escape(string $value): string
    {
        return htmlspecialchars($value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
    }

    private static function time(?int $microseconds): string
    {
        if ($microseconds === null) {
            return '—';
        }

        if ($microseconds < 1_000_000) {
            return sprintf('%.1Fms', $microseconds / 1_000);
        }

        if ($microseconds < 60_000_000) {
            return sprintf('%.2Fs', $microseconds / 1_000_000);
        }

        $seconds = (int) round($microseconds / 1_000_000, mode: PHP_ROUND_HALF_EVEN);

        return sprintf('%dm %02ds', intdiv($seconds, 60), $seconds % 60);
    }
}
