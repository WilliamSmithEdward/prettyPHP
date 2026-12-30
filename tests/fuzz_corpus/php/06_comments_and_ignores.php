<?php

/**
 * Leading docblock for the helper file.
 */

# Hash comment above declaration.
//This comment has no space and wraps across a long prose paragraph when formatted to a narrow column width so we test comment normalization and wrapping safely.
function example(int $a, int $b): int
{
    // prettyphp-ignore
    $kept = array(  1,   2,   3  );

    // prettyphp-ignore-start
    $block = [   'x'   =>   1,
                 'y'   =>   2 ];
    // prettyphp-ignore-end

    $x = $a + $b; // trailing comment
    return $x + count($kept) + count($block);
}
