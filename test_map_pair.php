<?php
// Offline unit checks, no real posts, credentials or network.
define('ABSPATH',__DIR__);
function add_action(...$args){}
function get_current_blog_id(){return 1;}
function wp_salt($s){return 'unit-test-only';}
function is_ssl(){return true;}
function get_post_type($id){return 'post';}
function get_post_status($id){return 'publish';}
function get_current_user_id(){return 1;}
function current_user_can(...$a){global $permission;return $permission;}
function user_can(...$a){global $permission;return $permission;}
function get_transient($s){global $m;return $m[$s]??false;}
function set_transient($s,$d,$t){global $m;$m[$s]=$d;return $t===180;}
function delete_transient($s){global $m;unset($m[$s]);return true;}
function wp_kses($s,$a){return strip_tags($s);}
class WP_Error {}
class Req {
    public $data;
    function get_url_params(){return ['id'=>12];}
    function get_json_params(){return $this->data;}
}
require __DIR__.'/ichigyo-map-preview/ichigyo-map-preview.php';
function check_it($test){if (!$test) throw new Exception('check failed');}
$permission=false;$r=new Req();
check_it(!ichigyo_mp_allowed($r));$permission=true;check_it(ichigyo_mp_allowed($r));
$r->data=['pair'=>ichigyo_mp_pair(12,'first'),'title'=>'test','table'=>'<table></table>','hash'=>str_repeat('f',64),'src'=>'https://example.org/'];
check_it(ichigyo_mp_issue($r) instanceof WP_Error);
$r->data['src']='https://www.google.com/maps/embed/v1/search?key=example&q=%E4%BE%8B%20Test&language=ja';
check_it(ichigyo_mp_issue($r)['id']===12);
check_it(ichigyo_mp_issue($r) instanceof WP_Error);
check_it(!ichigyo_mp_take(12,'other') && !ichigyo_mp_take(13,'first'));
check_it(ichigyo_mp_take(12,'first')['hash']===$r->data['hash']);
check_it(!ichigyo_mp_take(12,'first'));
ichigyo_mp_issue($r);$permission=false;check_it(!ichigyo_mp_take(12,'first'));
$permission=true;ichigyo_mp_issue($r);$m[array_key_first($m)]['until']=time()-1;
check_it(!ichigyo_mp_take(12,'first'));
echo "PAIR_TEST_OK\n";
