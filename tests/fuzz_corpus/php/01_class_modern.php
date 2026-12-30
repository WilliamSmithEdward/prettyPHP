<?php

declare(strict_types=1);

namespace App\Domain;

use DateTimeImmutable;
use Shop\Models\{Line, Order};
use function array_map;
use const PHP_EOL;

enum Status: string
{
    case Draft = 'draft';
    case Paid = 'paid';
    case Cancelled = 'cancelled';

    public function label(): string
    {
        return match ($this) {
            self::Draft => 'Draft',
            self::Paid => 'Paid',
            self::Cancelled => 'Cancelled',
        };
    }
}

#[Attribute(Attribute::TARGET_CLASS | Attribute::TARGET_METHOD)]
#[Tag('billing'), Tag('v2')]
final class OrderProcessor
{
    public private(set) int $count = 0;

    public string $name {
        get => strtoupper($this->rawName);
        set(string $value) {
            $this->rawName = trim($value);
        }
    }

    public function __construct(
        private readonly string $prefix,
        private string $rawName = 'default',
        public (Countable&Iterator)|null $items = null
    ) {
    }

    public function summarize(Order $order, ?DateTimeImmutable $at = null): string
    {
        $summary = $order
            ->lines()
            ->filter(fn(Line $l): bool => $l->amount > 0)
            ->map(function (Line $l) use ($at): array {
                return ['id' => $l->id, 'at' => $at?->format('c') ?? 'now'];
            });

        $piped = '  hello  ' |> trim(...) |> strtoupper(...);

        return $this->prefix . ':' . $piped . ':' . count(array_map(strval(...), $summary)) . PHP_EOL;
    }
}
