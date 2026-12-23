<?php
/**
 * Plugin Name: Ichigyo Map Preview
 * Description: 投稿編集者が指定した地図と比較表を同じブラウザで一度だけ確認。投稿とログイン状態は変更しません。
 * Version: 1.0.0
 * Requires PHP: 7.4
 */
defined('ABSPATH') || exit;

function ichigyo_mp_allowed($req) {
    $id = (int) $req->get_url_params()['id'];
    return is_ssl() && get_post_type($id) === 'post'
        && in_array(get_post_status($id), ['draft','publish'], true)
        && current_user_can('edit_post', $id);
}
function ichigyo_mp_slot($id,$pair) {
    return 'ichigyo_mp_' . hash('sha256',get_current_blog_id().':'.$id.':'.$pair);
}
function ichigyo_mp_pair($id,$secret) {
    return substr(hash_hmac('sha256',get_current_blog_id().':'.$id.':'.$secret,wp_salt('nonce')),0,32);
}
function ichigyo_mp_issue($req) {
    $id = (int) $req->get_url_params()['id'];
    $v = $req->get_json_params();
    $bad = new WP_Error('invalid_preview','Invalid preview',['status'=>400]);
    foreach (['pair','hash','src','title','table'] as $k) {
        if (!isset($v[$k]) || !is_string($v[$k])) return $bad;
    }
    if (!preg_match('/^[a-f0-9]{32}$/D',$v['pair']) || !preg_match('/^[a-f0-9]{64}$/D',$v['hash'])
        || strlen($v['title'])>500 || strlen($v['table'])>60000
        || !preg_match('~^https://www\.google\.com/maps/embed/v1/search\?key=[A-Za-z0-9_-]+&q=(?:[a-zA-Z0-9_.+-]|%[0-9a-fA-F]{2})+&language=ja$~D',$v['src'])) return $bad;
    $slot = ichigyo_mp_slot($id,$v['pair']);
    $data = ['uid'=>get_current_user_id(),'until'=>time()+180,'hash'=>$v['hash'],
        'src'=>$v['src'],'title'=>$v['title'],'table'=>wp_kses($v['table'],array_fill_keys(
            ['table','thead','tbody','th','tr','td','strong','br'],[]))];
    if (get_transient($slot)!==false || !set_transient($slot,$data,180)) return $bad;
    return ['id'=>$id,'hash'=>$data['hash'],'ttl'=>180];
}
add_action('rest_api_init',static function(){
    register_rest_route('ichigyo-map/v1','/preview/(?P<id>[1-9][0-9]*)',[
        'methods'=>'POST','callback'=>'ichigyo_mp_issue','permission_callback'=>'ichigyo_mp_allowed'
    ]);
});
function ichigyo_mp_take($id,$secret) {
    $key=ichigyo_mp_slot($id,ichigyo_mp_pair($id,$secret));
    $v=get_transient($key);
    if (!$v || !delete_transient($key) || $v['until']<=time()
        || !user_can($v['uid'],'edit_post',$id) || get_post_type($id)!=='post'
        || !in_array(get_post_status($id),['draft','publish'],true)) return false;
    return $v;
}
add_action('parse_request',static function(){
    if (!isset($_GET['ichigyo_map']) || $_GET['ichigyo_map']!=='1') return;
    nocache_headers();
    header('Cache-Control: private, no-store, max-age=0');
    header('X-Robots-Tag: noindex, nofollow, noarchive');
    header("Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; frame-src https://www.google.com; frame-ancestors 'none'; base-uri 'none'; form-action 'none'");
    header('Referrer-Policy: strict-origin-when-cross-origin');
    $id=filter_var($_GET['p']??0,FILTER_VALIDATE_INT);
    if (!is_ssl() || $_SERVER['REQUEST_METHOD']!=='GET' || !$id || $id<1 || ($_GET['preview']??'')!=='true') {
        status_header(400); exit;
    }
    $name='__Host-ichigyo_map';
    $secret=$_COOKIE[$name]??'';
    if (!is_string($secret) || !preg_match('/^[0-9a-f]{64}$/D',$secret)) $secret=bin2hex(random_bytes(32));
    $data=ichigyo_mp_take($id,$secret);
    setcookie($name,$data?'':$secret,['expires'=>$data?1:time()+300,'path'=>'/','secure'=>true,'httponly'=>true,'samesite'=>'Strict']);
    header('Content-Type: text/html; charset=UTF-8');
    echo '<!doctype html><html lang="ja"><meta charset="utf-8"><title>地図プレビュー</title><style>body{max-width:900px;margin:2em auto;font:16px sans-serif}td,th{padding:6px;border:1px solid #ccc}iframe,table{width:100%}</style>';
    echo '<p>WordPress 地図プレビュー ・ 投稿 '.(int)$id.'</p>';
    if (!$data) {
        echo '<p>確認番号 '.esc_html(ichigyo_mp_pair($id,$secret)).'</p><p>連携後にこのページを再読み込みしてください。</p>';
    } else {
        echo '<h1>'.esc_html($data['title']).'</h1><p>照合用 '.esc_html($data['hash']).'</p>';
        echo $data['table'];
        echo '<iframe title="地域の教室地図" width="100%" height="450" style="border:0" loading="lazy" allowfullscreen referrerpolicy="no-referrer-when-downgrade" src="'.esc_attr($data['src']).'"></iframe>';
    }
    echo '</html>';exit;
},0);
