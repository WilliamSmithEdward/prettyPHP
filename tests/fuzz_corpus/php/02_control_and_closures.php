<?php

function classify(int $x, array $items): int
{
    $total = 0;
    if ($x === 0) {
        return 0;
    } else if ($x < 0) {
        $total = -$x;
    } else {
        $total = $x;
    }

    switch ($total) {
        case 1:
        case 2:
            $total += 10;
            break;
        default:
            $total *= 2;
            break;
    }

    try {
        foreach ($items as $k => $v) {
            $total += is_int($v) ? $v : 0;
        }
    } catch (RuntimeException|InvalidArgumentException $e) {
        $total = -1;
    } finally {
        $total += 1;
    }

    do {
        $total--;
    } while ($total > 100);

    return ($total);
}
