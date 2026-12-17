<?php
// Run with WP-CLI eval-file against an isolated database only.
if (home_url() !== 'http://guard-test.invalid' || !defined('ICHIGYO_AUTOMATION_USER_ID')) {
    exit(2);
}

function guard_expect($condition, string $name): void {
    if (!$condition) {
        throw new RuntimeException($name);
    }
    echo $name . PHP_EOL;
}

function guard_rest(string $route, array $input): WP_REST_Response {
    $r = new WP_REST_Request('POST', $route);
    $r->set_header('Content-Type', 'application/json');
    $r->set_body(wp_json_encode($input));
    return rest_do_request($r);
}

function guard_payload(int $id, string $secret, array $extra = []): array {
    $post = get_post($id);
    $cat = wp_get_post_categories($id);
    sort($cat, SORT_NUMERIC);
    $manifest = wp_json_encode(array_replace([
        'version' => 1,
        'site' => home_url(),
        'id' => $id,
        'profile' => 'ichigyo-normal-v1',
        'action' => 'publish-draft',
        'expires' => time() + 120,
        'nonce' => bin2hex(random_bytes(24)),
        'revision' => [
            'sha256' => hash('sha256', $post->post_content),
            'title_sha256' => hash('sha256', $post->post_title),
            'excerpt_sha256' => hash('sha256', $post->post_excerpt),
            'slug' => $post->post_name,
            'categories' => $cat,
            'tags' => [],
            'featured' => (int) get_post_thumbnail_id($id),
        ],
    ], $extra));
    return [
        'manifest' => $manifest,
        'signature' => base64_encode(sodium_crypto_sign_detached($manifest, $secret)),
    ];
}

$secret = base64_decode((string) getenv('ICHIGYO_GUARD_TEST_SECRET'), true);
guard_expect(is_string($secret) && strlen($secret) === SODIUM_CRYPTO_SIGN_SECRETKEYBYTES, 'isolated key loaded');
wp_set_current_user(ICHIGYO_AUTOMATION_USER_ID);
$post = guard_rest('/wp/v2/posts', [
    'title' => 'Isolated verification',
    'slug' => 'isolated-verification',
    'status' => 'draft',
    'content' => '<!-- wp:paragraph --><p>Fixture.</p><!-- /wp:paragraph -->',
]);
guard_expect($post->get_status() === 201, 'draft creation allowed');
$id = $post->get_data()['id'];
$release = '/ichigyo/v1/release/' . $id;
$original = get_post($id)->post_content;
guard_expect(guard_rest('/wp/v2/posts', [
    'status' => 'publish', 'title' => 'Direct publish attempt',
])->get_status() === 403, 'new public post without signature rejected');
guard_expect(guard_rest('/wp/v2/posts/' . $id, ['status' => 'publish'])->get_status() === 403, 'unsigned status transition rejected');
guard_expect(guard_rest('/wp/v2/posts/' . $id, [
    'status' => 'future', 'date' => gmdate('Y-m-d\TH:i:s', time() + 86400),
])->get_status() === 403, 'unsigned scheduling rejected');
guard_expect(guard_rest($release, [])->get_status() === 403, 'absent approval rejected');
$wrong = guard_payload($id, $secret, ['id' => $id + 1]);
guard_expect(guard_rest($release, $wrong)->get_status() === 403, 'approval for another post rejected');
$expired = guard_payload($id, $secret, ['expires' => time() - 1]);
guard_expect(guard_rest($release, $expired)->get_status() === 403, 'expired approval rejected');
$forged = guard_payload($id, $secret);
$forged['signature'] = base64_encode(random_bytes(SODIUM_CRYPTO_SIGN_BYTES));
guard_expect(guard_rest($release, $forged)->get_status() === 403, 'forged approval rejected');
$tampered = guard_payload($id, $secret);
guard_expect(guard_rest('/wp/v2/posts/' . $id, ['content' => 'Changed after approval'])->get_status() === 200, 'draft editing allowed');
guard_expect(guard_rest($release, $tampered)->get_status() === 409, 'changed draft rejected');
guard_expect(guard_rest('/wp/v2/posts/' . $id, ['content' => $original])->get_status() === 200, 'draft restored');
guard_expect(guard_rest($release, $tampered)->get_status() === 409, 'used approval still rejected after restoration');
$valid = guard_payload($id, $secret);
guard_expect(guard_rest($release, $valid)->get_status() === 200, 'signed exact draft released');
guard_expect(get_post_status($id) === 'publish' && get_post($id)->post_content === $original, 'public revision matches');
guard_expect(guard_rest($release, $valid)->get_status() === 409, 'replay rejected');
guard_expect(guard_rest('/wp/v2/posts/' . $id, ['content' => 'Changed after release'])->get_status() === 403, 'direct public editing rejected');
