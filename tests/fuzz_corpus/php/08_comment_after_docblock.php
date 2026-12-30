<?php

/**
 * Docblock before function.
 */ // Inline comment on closing line of docblock.
// Standalone prose comment that should not merge with the inline comment above even when wrapped.
function demo(): void
{
    /* inner block */ // inline after inner block
    $x = 1;
}
/* trailing eof block */