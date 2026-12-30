<?php
namespace Legacy\Compat {
use Foo\Bar as Baz;
use Alpha\Beta;

trait Logging {
    public function log(string $msg): void {}
}

interface Runner {
    public function run(array $args = array()): mixed;
}

class Worker implements Runner {
    use Logging;
    static protected array $defaults = array("one" => 1, "two" => 2, "three" => 3);
    public function run(array $args = array()): mixed {
        $doc = <<<EOT
Hello $args[0]
EOT;
        $now = <<<'NOW'
Literal $text here
NOW;
        [$first, , $third] = [1, 2, 3];
        $anon = new class ($first) {
            public function __construct(public int $v) {}
        };
        return [$doc, $now, $third, $anon->v, self::$defaults];
    }
}
}
?>
