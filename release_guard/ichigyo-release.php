<?php
/**
 * Plugin Name: ICHIGYO Release Guard
 * Description: Requires a signed ICHIGYO release for public writes by the configured automation account.
 */
defined('ABSPATH') || exit;

final class Ichigyo_Release_Guard {
    private static ?int $approved_post = null;

    public static function boot(): void {
        add_filter('rest_pre_insert_post', [self::class, 'check_rest'], PHP_INT_MAX, 2);
        add_filter('wp_insert_post_data', [self::class, 'check_write'], PHP_INT_MAX, 4);
        add_action('rest_api_init', [self::class, 'register_route']);
    }

    private static function automation(): bool {
        return defined('ICHIGYO_AUTOMATION_USER_ID')
            && (int) ICHIGYO_AUTOMATION_USER_ID > 0
            && get_current_user_id() === (int) ICHIGYO_AUTOMATION_USER_ID;
    }

    private static function is_live(string $status): bool {
        return in_array($status, ['publish', 'future'], true);
    }

    private static function rejects(int $id, string $status): bool {
        if (!self::automation() || ($id > 0 && self::$approved_post === $id)) {
            return false;
        }
        return self::is_live($status)
            || ($id > 0 && self::is_live((string) get_post_status($id)));
    }

    private static function denied(): WP_Error {
        return new WP_Error(
            'ichigyo_release_required',
            '公開または公開記事の編集には、検査済みの版に対する署名が必要です。',
            ['status' => 403]
        );
    }

    public static function check_rest($post, WP_REST_Request $request) {
        $id = (int) ($request['id'] ?? 0);
        return self::rejects($id, (string) ($post->post_status ?? ''))
            ? self::denied()
            : $post;
    }

    public static function check_write(array $data, array $postarr, array $original, bool $update): array {
        if (($data['post_type'] ?? '') !== 'post') {
            return $data;
        }
        $id = (int) ($postarr['ID'] ?? 0);
        if (!self::rejects($id, (string) ($data['post_status'] ?? ''))) {
            return $data;
        }

        // wp_insert_post_data cannot return WP_Error. Block before the SQL write.
        wp_die(self::denied(), '', ['response' => 403]);
    }

    public static function register_route(): void {
        register_rest_route('ichigyo/v1', '/release/(?P<id>[1-9][0-9]*)', [
            'methods' => 'POST',
            'permission_callback' => static function (WP_REST_Request $request): bool {
                return self::automation() && current_user_can('edit_post', (int) $request['id']);
            },
            'callback' => [self::class, 'release'],
        ]);
    }

    private static function sorted_ids(array $ids): array {
        $ids = array_values(array_unique(array_map('intval', $ids)));
        sort($ids, SORT_NUMERIC);
        return $ids;
    }

    private static function fingerprint(WP_Post $post): array {
        return [
            'sha256' => hash('sha256', $post->post_content),
            'title_sha256' => hash('sha256', $post->post_title),
            'excerpt_sha256' => hash('sha256', $post->post_excerpt),
            'slug' => $post->post_name,
            'categories' => self::sorted_ids(wp_get_post_categories($post->ID)),
            'tags' => self::sorted_ids(wp_get_post_tags($post->ID, ['fields' => 'ids'])),
            'featured' => (int) get_post_thumbnail_id($post->ID),
        ];
    }

    public static function release(WP_REST_Request $request) {
        if (!defined('ICHIGYO_RELEASE_PUBLIC_KEY') || !function_exists('sodium_crypto_sign_verify_detached')) {
            return new WP_Error('ichigyo_release_unconfigured', '公開用の検証鍵が設定されていません。', ['status' => 503]);
        }
        $json = $request->get_json_params();
        if (!is_array($json) || !isset($json['manifest'], $json['signature'])
            || !is_string($json['manifest']) || !is_string($json['signature'])
            || strlen($json['manifest']) > 8192 || strlen($json['signature']) > 128) {
            return self::denied();
        }
        $key = base64_decode((string) ICHIGYO_RELEASE_PUBLIC_KEY, true);
        $signature = base64_decode($json['signature'], true);
        if ($key === false || $signature === false || strlen($key) !== SODIUM_CRYPTO_SIGN_PUBLICKEYBYTES
            || strlen($signature) !== SODIUM_CRYPTO_SIGN_BYTES
            || !sodium_crypto_sign_verify_detached($signature, $json['manifest'], $key)) {
            return self::denied();
        }

        $approval = json_decode($json['manifest'], true);
        $id = (int) $request['id'];
        $now = time();
        if (!is_array($approval) || ($approval['version'] ?? null) !== 1
            || ($approval['site'] ?? null) !== untrailingslashit(home_url())
            || ($approval['id'] ?? null) !== $id
            || ($approval['profile'] ?? null) !== 'ichigyo-normal-v1'
            || ($approval['action'] ?? null) !== 'publish-draft'
            || !is_int($approval['expires'] ?? null)
            || $approval['expires'] < $now || $approval['expires'] > $now + 600
            || !is_string($approval['nonce'] ?? null) || !preg_match('/\A[0-9a-f]{48}\z/', $approval['nonce'])) {
            return self::denied();
        }

        // add_option uses the unique option_name index, so competing requests cannot reuse approval.
        if (!add_option('ichigyo_release_used_' . $approval['nonce'], $approval['expires'], '', false)) {
            return new WP_Error('ichigyo_release_used', 'この公開承認は使用済みです。', ['status' => 409]);
        }
        return self::release_checked_draft($id, $approval['revision'] ?? null);
    }

    private static function release_checked_draft(int $id, $revision) {
        global $wpdb;
        if ($wpdb->query('START TRANSACTION') === false) {
            return new WP_Error('ichigyo_release_lock', '下書きに公開用のロックを取得できません。', ['status' => 503]);
        }

        $committed = false;
        try {
            $locked_id = $wpdb->get_var($wpdb->prepare(
                "SELECT ID FROM {$wpdb->posts} WHERE ID = %d FOR UPDATE",
                $id
            ));
            clean_post_cache($id);
            $post = $locked_id ? get_post($id) : null;
            if (!$post || $post->post_type !== 'post' || $post->post_status !== 'draft'
                || self::fingerprint($post) !== $revision) {
                return new WP_Error('ichigyo_release_mismatch', '検査した版と現在の下書きが一致しません。', ['status' => 409]);
            }

            self::$approved_post = $id;
            try {
                $result = wp_update_post(['ID' => $id, 'post_status' => 'publish'], true);
            } finally {
                self::$approved_post = null;
            }
            if (is_wp_error($result)) {
                return $result;
            }
            clean_post_cache($id);
            $saved = get_post($id);
            if (!$saved || $saved->post_status !== 'publish' || self::fingerprint($saved) !== $revision
                || $wpdb->query('COMMIT') === false) {
                return new WP_Error('ichigyo_release_readback', '検査済みの版を公開として保存できませんでした。', ['status' => 500]);
            }
            $committed = true;
            return rest_ensure_response(['id' => $id, 'status' => 'publish', 'url' => get_permalink($id)]);
        } finally {
            if (!$committed) {
                $wpdb->query('ROLLBACK');
                clean_post_cache($id);
            }
        }
    }
}

Ichigyo_Release_Guard::boot();
