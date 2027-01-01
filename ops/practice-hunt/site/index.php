<?php
// The Midnight Carnival practice hunt: every page of the site.
//
// The hunt itself (rounds, puzzles, answers, which round opens after which meta) is
// ../hunt.json, written by ../build.py and kept out of the web folder so the answers
// are never served. The team's progress is one file, ../data/state.json: it is the
// same for everybody, as on a real hunt's site, and /reset empties it.
//
// Runs on PHP 7.4 or later with nothing installed. Try it on your own machine:
//     php -S 0.0.0.0:8392 -t ops/practice-hunt/site ops/practice-hunt/site/index.php

declare(strict_types=1);

$path = parse_url($_SERVER['REQUEST_URI'] ?? '/', PHP_URL_PATH) ?: '/';
if (PHP_SAPI === 'cli-server' && preg_match('#^/[a-z]+\.(css|png)$#', $path) && is_file(__DIR__ . $path)) {
    return false;   // php's own test server: let it serve style.css and logo.png itself, and nothing else
}

$HUNT = json_decode((string) file_get_contents(__DIR__ . '/../hunt.json'), true);
$DATA_DIR = getenv('CARNIVAL_DATA') ?: __DIR__ . '/../data';
$STATE_FILE = $DATA_DIR . '/state.json';

header('Cache-Control: no-store');
header('X-Robots-Tag: noindex');

// ---------------------------------------------------------------- small helpers

function h(string $s): string
{
    return htmlspecialchars($s, ENT_QUOTES, 'UTF-8');
}

/** An answer as it is compared: capitals and digits only, so "step right up!" matches STEP RIGHT UP. */
function norm(string $s): string
{
    return (string) preg_replace('/[^A-Z0-9]/', '', strtoupper($s));
}

function words(array $names): string
{
    if (count($names) < 2) {
        return (string) ($names[0] ?? '');
    }
    $last = array_pop($names);
    return implode(', ', $names) . ' and ' . $last;
}

// ---------------------------------------------------------------- the team's progress

function read_state(): array
{
    global $STATE_FILE;
    $raw = is_file($STATE_FILE) ? (string) file_get_contents($STATE_FILE) : '';
    $state = json_decode($raw, true);
    return is_array($state) && isset($state['solved']) && is_array($state['solved']) ? $state : ['solved' => []];
}

/** Change the progress file under a lock, so two people answering at once both count. False if it cannot be saved. */
function change_state(callable $change): bool
{
    global $DATA_DIR, $STATE_FILE;
    if (!is_dir($DATA_DIR) && !@mkdir($DATA_DIR, 0775, true)) {
        return false;
    }
    $f = @fopen($STATE_FILE, 'c+');
    if ($f === false) {
        return false;
    }
    flock($f, LOCK_EX);
    $state = json_decode((string) stream_get_contents($f), true);
    if (!is_array($state) || !isset($state['solved']) || !is_array($state['solved'])) {
        $state = ['solved' => []];
    }
    $state = $change($state);
    rewind($f);
    ftruncate($f, 0);
    fwrite($f, (string) json_encode($state, JSON_PRETTY_PRINT));
    fflush($f);
    flock($f, LOCK_UN);
    fclose($f);
    return true;
}

/** The answers found so far for one puzzle, in the puzzle's own order. */
function found(array $state, string $key): array
{
    global $HUNT;
    $have = $state['solved'][$key] ?? [];
    return array_values(array_filter($HUNT['puzzles'][$key]['answers'], function ($a) use ($have) {
        return in_array($a, $have, true);
    }));
}

function is_solved(array $state, string $key): bool
{
    global $HUNT;
    return count(found($state, $key)) >= count($HUNT['puzzles'][$key]['answers']);
}

function round_named(?string $name): ?array
{
    global $HUNT;
    foreach ($HUNT['rounds'] as $r) {
        if ($r['name'] === $name) {
            return $r;
        }
    }
    return null;
}

function round_open(array $state, array $round): bool
{
    foreach ($round['opens_after'] as $meta) {
        if (!is_solved($state, $meta)) {
            return false;
        }
    }
    return true;
}

/** A puzzle outside every round is always open; any other opens with its round. */
function puzzle_open(array $state, string $key): bool
{
    global $HUNT;
    $round = round_named($HUNT['puzzles'][$key]['round']);
    return $round === null || round_open($state, $round);
}

/** "Opens when The Midway is solved." For the finale, with how far along the team is. */
function opens_when(array $state, array $round): string
{
    global $HUNT;
    $need = $round['opens_after'];
    if ($round['kind'] === 'finale') {
        $done = count(array_filter($need, function ($k) use ($state) {
            return is_solved($state, $k);
        }));
        return 'Opens when every other round is solved (' . $done . ' of ' . count($need) . ' so far).';
    }
    if ($need === $HUNT['gate']) {
        return 'Opens when the three puzzles at the gate are solved.';
    }
    $names = array_map(function ($k) use ($HUNT) {
        return $HUNT['puzzles'][$k]['name'];
    }, $need);
    return 'Opens when ' . words($names) . ' ' . (count($names) > 1 ? 'are' : 'is') . ' solved.';
}

// ---------------------------------------------------------------- pieces of a page

function page(string $title, string $crumb, string $body, int $status = 200): void
{
    http_response_code($status);
    $bar = $crumb === '' ? '' : '<nav>' . $crumb . '</nav>';
    echo '<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>' . h($title) . '</title>
<link rel="icon" href="/logo.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Karla:wght@400;700&amp;family=Ultra&amp;display=swap" rel="stylesheet">
<link rel="stylesheet" href="/style.css?v=' . filemtime(__DIR__ . '/style.css') . '">
</head>
<body>
<header class="top">
    <a class="home" href="/"><img src="/logo.png" alt="" width="44" height="44">Midnight Carnival</a>
    ' . $bar . '
</header>
<main>
' . $body . '
</main>
<footer>A practice hunt. Progress here is shared by the whole team. <a href="/reset">Start the hunt again</a></footer>
</body>
</html>
';
}

/** The puzzles of a round or of the gate, as a list: solved ones ticked, with their answers.
 *  A round's meta goes last, in bold and a little larger. */
function puzzle_list(array $state, array $keys, ?string $meta = null): string
{
    global $HUNT;
    $out = '';
    foreach ($meta === null ? $keys : array_merge($keys, [$meta]) as $k) {
        $p = $HUNT['puzzles'][$k];
        $got = found($state, $k);
        $done = is_solved($state, $k);
        $mark = $done
            ? '<span class="tick" aria-label="Solved">&#10003;</span>'
            : '<span class="tick todo" aria-hidden="true"></span>';
        $tail = $got ? ' <span class="ans">' . h(implode(' / ', $got)) . ($done ? '' : ' &hellip;') . '</span>' : '';
        $class = trim(($done ? 'done' : '') . ($k === $meta ? ' is-meta' : ''));
        $out .= '<li' . ($class ? ' class="' . $class . '"' : '') . '>' . $mark
            . '<a href="/puzzle/' . h($k) . '">' . h($p['name']) . '</a>' . $tail . '</li>';
    }
    return '<ul class="list">' . $out . '</ul>';
}

function crumb(?array $round): string
{
    $c = '<a href="/">All rounds</a>';
    if ($round !== null) {
        $c .= ' <span>&rsaquo;</span> <a href="/round/' . h($round['slug']) . '">' . h($round['name']) . '</a>';
    }
    return $c;
}

// ---------------------------------------------------------------- the pages

function front_page(array $state): void
{
    global $HUNT;
    $total = count($HUNT['puzzles']);
    $solved = count(array_filter(array_keys($HUNT['puzzles']), function ($k) use ($state) {
        return is_solved($state, $k);
    }));
    $in = count(array_filter($HUNT['gate'], function ($k) use ($state) {
        return is_solved($state, $k);
    })) === count($HUNT['gate']);
    $cards = '<section class="round gate"><div class="stub">At the gate</div><h2>Tickets Please!</h2>'
        . '<p>' . ($in ? 'The gate is open. Go on in.' : 'Nobody gets in until all three of these are solved.') . '</p>'
        . puzzle_list($state, $HUNT['gate']) . '</section>';
    foreach ($HUNT['rounds'] as $r) {
        $stub = $r['kind'] === 'finale' ? 'Finale' : 'Round';
        if (!round_open($state, $r)) {
            $cards .= '<section class="round locked"><div class="stub">Locked</div><h2>' . h($r['name']) . '</h2>'
                . '<p>' . h(opens_when($state, $r)) . '</p></section>';
            continue;
        }
        $cards .= '<section class="round"><div class="stub">' . $stub . '</div>'
            . '<h2><a href="/round/' . h($r['slug']) . '">' . h($r['name']) . '</a></h2><p>' . h($r['line']) . '</p>'
            . puzzle_list($state, $r['puzzles'], $r['meta']) . '</section>';
    }
    $flash = ($_GET['r'] ?? '') === 'reset' ? '<p class="flash ok">The hunt has been started again. Nothing is solved.</p>' : '';
    $bulbs = str_repeat('<i></i>', 14);
    page('Midnight Carnival Hunt', '', $flash . '
<div class="sign"><div class="bulbs top-row">' . $bulbs . '</div>
    <h1>Midnight Carnival</h1><p>A practice hunt. One night only.</p>
<div class="bulbs bottom-row">' . $bulbs . '</div></div>
<p class="progress"><b>' . $solved . '</b> of ' . $total . ' solved. Reload to see what the team has opened.</p>
<div class="rounds">' . $cards . '</div>');
}

function locked_page(array $state, array $round, string $what): void
{
    page($round['name'] . ' · Midnight Carnival', '<a href="/">All rounds</a>', '
<div class="stub">Locked</div>
<h1>' . h($what) . ' is not open yet.</h1>
<p class="flavour">' . h($round['name']) . ': ' . lcfirst(h(opens_when($state, $round))) . '</p>', 403);
}

function round_page(array $state, array $round): void
{
    global $HUNT;
    if (!round_open($state, $round)) {
        locked_page($state, $round, $round['name']);
        return;
    }
    $names = array_map(function ($k) use ($HUNT) {
        return $HUNT['puzzles'][$k]['name'];
    }, $round['puzzles']);
    $copy = '';
    if ($names) {
        $copy = '<div class="copybox"><h2>Add them all at once</h2>'
            . '<p>On the dashboard: <b>New puzzle</b>, then <b>Add several at once</b>. One name per line.</p>'
            . '<textarea id="names" readonly rows="' . count($names) . '">' . h(implode("\n", $names)) . '</textarea>'
            . '<button type="button" id="copy">Copy the names</button>'
            . '<script>document.getElementById("copy").addEventListener("click", function () {'
            . 'var t = document.getElementById("names"), b = this; t.select();'
            . 'var done = function () { b.textContent = "Copied"; };'
            . 'if (navigator.clipboard) { navigator.clipboard.writeText(t.value).then(done, function () { document.execCommand("copy"); done(); }); }'
            . 'else { document.execCommand("copy"); done(); } });</script></div>';
    }
    page($round['name'] . ' · Midnight Carnival', '<a href="/">All rounds</a>', '
<div class="stub">' . ($round['kind'] === 'finale' ? 'Finale' : 'Round') . '</div>
<h1>' . h($round['name']) . '</h1>
<p class="flavour">' . h($round['line']) . '</p>
<div class="poster">' . puzzle_list($state, $round['puzzles'], $round['meta']) . '</div>' . $copy);
}

function puzzle_page(array $state, string $key): void
{
    global $HUNT;
    $p = $HUNT['puzzles'][$key];
    $round = round_named($p['round']);
    if (!puzzle_open($state, $key)) {
        locked_page($state, $round, $p['name']);
        return;
    }
    $stub = $p['kind'] === 'meta' ? 'Meta' : ($p['kind'] === 'finale' ? 'Finale' : ($p['round'] ?? 'At the gate'));
    $got = found($state, $key);
    $want = count($p['answers']);
    $done = count($got) >= $want;

    $said = [
        'ok' => ['ok', $done ? 'Correct. Solved for the whole team.' : 'Correct. That is one of its answers.'],
        'dup' => ['ok', 'Correct, and the team already had that one.'],
        'no' => ['no', 'Not that. Try again.'],
        'empty' => ['no', 'Type an answer first.'],
        'fail' => ['no', 'The site could not save that: its data folder cannot be written to. Tell whoever runs the site.'],
    ];
    $r = $said[$_GET['r'] ?? ''] ?? null;
    $flash = $r ? '<p class="flash ' . $r[0] . '" role="status">' . h($r[1]) . '</p>' : '';

    $box = '<div class="answerbox">' . $flash;
    if ($got) {
        $box .= '<p class="solved"><span class="tick" aria-hidden="true">&#10003;</span> '
            . ($done ? 'Solved: ' : 'Found so far: ') . '<b>' . h(implode(' / ', $got)) . '</b></p>';
    }
    if (!$done) {
        if ($want > 1) {
            $box .= '<p>This puzzle has ' . $want . ' answers. Enter them one at a time.</p>';
        }
        $box .= '<form method="post" action="/puzzle/' . h($key) . '"><label for="answer">Your answer</label>'
            . '<div class="row"><input id="answer" name="answer" maxlength="60" autocomplete="off" autocapitalize="characters" spellcheck="false" required>'
            . '<button type="submit">Check</button></div></form>';
    } else {
        // what solving this meta opened, if anything
        $opened = [];
        foreach ($HUNT['rounds'] as $r2) {
            if (in_array($key, $r2['opens_after'], true) && round_open($state, $r2)) {
                $opened[] = '<a href="/round/' . h($r2['slug']) . '">' . h($r2['name']) . '</a>';
            }
        }
        if ($opened) {
            $box .= '<p class="opened">Now open: ' . implode(', ', $opened) . '</p>';
        }
    }
    $box .= '</div>';

    $give = '';
    if ($p['offer_answer'] && !$done) {
        $give = '<details class="giveaway"><summary>Just give me the answer</summary><p>'
            . h(implode(' and ', $p['answers'])) . '</p></details>';
    }
    page($p['name'] . ' · Midnight Carnival', crumb($round), '
<div class="stub">' . h($stub) . '</div>
<h1>' . h($p['name']) . '</h1>
<p class="flavour">' . h($p['flavour']) . '</p>
<div class="poster">' . $p['body'] . '</div>' . $give . $box);
}

function answer_puzzle(string $key): void
{
    global $HUNT;
    $p = $HUNT['puzzles'][$key];
    $guess = norm((string) ($_POST['answer'] ?? ''));
    $result = $guess === '' ? 'empty' : 'no';
    if ($guess !== '' && puzzle_open(read_state(), $key)) {
        $saved = change_state(function (array $state) use ($key, $p, $guess, &$result) {
            foreach ($p['answers'] as $a) {
                if (norm($a) !== $guess) {
                    continue;
                }
                $have = $state['solved'][$key] ?? [];
                if (in_array($a, $have, true)) {
                    $result = 'dup';
                } else {
                    $have[] = $a;
                    $state['solved'][$key] = $have;
                    $result = 'ok';
                }
            }
            return $state;
        });
        if (!$saved) {
            $result = 'fail';
        }
    }
    header('Location: /puzzle/' . $key . '?r=' . $result, true, 303);
}

function reset_page(array $state): void
{
    global $HUNT;
    $said = '';
    if ($_SERVER['REQUEST_METHOD'] === 'POST') {
        if (norm((string) ($_POST['confirm'] ?? '')) === 'RESET') {
            $saved = change_state(function (array $old) {
                return ['solved' => [], 'reset_at' => gmdate('c')];
            });
            if ($saved) {
                header('Location: /?r=reset', true, 303);
                return;
            }
            $said = '<p class="flash no" role="status">The site could not save that: its data folder cannot be written to.</p>';
        } else {
            $said = '<p class="flash no" role="status">Type the word RESET to go ahead.</p>';
        }
    }
    $solved = count(array_filter(array_keys($HUNT['puzzles']), function ($k) use ($state) {
        return is_solved($state, $k);
    }));
    page('Start again · Midnight Carnival', '<a href="/">All rounds</a>', '
<div class="stub">Careful</div>
<h1>Start the hunt again</h1>
<p class="flavour">This forgets every answer entered on this site, for everybody, and locks the later rounds again.
Right now ' . $solved . ' of ' . count($HUNT['puzzles']) . ' are solved. It changes nothing on the dashboard or in Discord.</p>
<div class="answerbox">' . $said . '
<form method="post" action="/reset"><label for="confirm">Type RESET to go ahead</label>
<div class="row"><input id="confirm" name="confirm" maxlength="10" autocomplete="off" autocapitalize="characters" spellcheck="false" required>
<button type="submit" class="danger">Start again</button></div></form></div>');
}

// ---------------------------------------------------------------- which page

$path = rtrim($path, '/');
$state = read_state();
$method = $_SERVER['REQUEST_METHOD'] ?? 'GET';

if ($path === '' || $path === '/index.php') {
    front_page($state);
} elseif ($path === '/reset') {
    reset_page($state);
} elseif (preg_match('#^/puzzle/([a-z0-9-]+)$#', $path, $m) && isset($HUNT['puzzles'][$m[1]])) {
    if ($method === 'POST') {
        answer_puzzle($m[1]);
    } else {
        puzzle_page($state, $m[1]);
    }
} elseif (preg_match('#^/round/([a-z0-9-]+)$#', $path, $m) && ($found = array_values(array_filter($HUNT['rounds'], function ($r) use ($m) {
    return $r['slug'] === $m[1];
})))) {
    round_page($state, $found[0]);
} else {
    page('Not here · Midnight Carnival', '<a href="/">All rounds</a>', '
<div class="stub">Lost</div><h1>Nothing at this address.</h1>
<p class="flavour">The carnival moves things about. Try the <a href="/">front gate</a>.</p>', 404);
}
