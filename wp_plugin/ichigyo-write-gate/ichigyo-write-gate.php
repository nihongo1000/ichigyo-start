<?php
/**
 * Plugin Name: ICHIGYO 書き込みの門
 * Description: アプリケーションパスワード（ICHIGYO などのAIの道具）からの書き込みを、ブログの側で確かめます。スクリプト・知らない埋め込み枠・フォームが新しく入る書き込み、公開中の記事の吹き出し・箇条書き・表・画像を減らす書き込み、プラグイン・設定・ユーザーへの書き込み、1日の上限をこえる書き込みを断ります。AI が道具を通らずに直接書きこんでも、ここで止まります。
 * Version: 1.0.0
 * Author: ICHIGYO
 * Requires at least: 5.6
 * Requires PHP: 7.2
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

final class Ichigyo_Write_Gate {
	const LOG_OPT     = 'ichigyo_write_gate_log';
	const COUNT_OPT   = 'ichigyo_write_gate_count';
	const CAP_UPDATE  = 10; // 公開中の記事・ページを書きかえてよい回数（1日・日本時間）
	const CAP_CREATE  = 10; // 新しく作ってよい記事・ページの数（1日）
	const LOG_KEEP    = 300;

	private static $app = false;

	/** 書きこんでよい REST の場所（これ以外への書き込みは、アプリケーションパスワードでは断る） */
	private static $allow_routes = array( '/wp/v2/posts', '/wp/v2/pages', '/wp/v2/media', '/wp/v2/tags', '/wp/v2/categories' );

	private static $allow_frame = array(
		'www.google.com/maps/embed', 'maps.google.com/maps', 'www.youtube.com/embed/', 'www.youtube-nocookie.com/embed/',
		'www.facebook.com/plugins/', 'www.instagram.com/p/', 'www.instagram.com/reel/', 'platform.twitter.com/embed/', 'player.vimeo.com/video/',
	);
	private static $allow_script = array(
		'www.instagram.com/embed.js', 'platform.twitter.com/widgets.js', 'connect.facebook.net/ja_JP/sdk.js', 'connect.facebook.net/en_US/sdk.js',
	);

	public static function init() {
		add_action( 'application_password_did_authenticate', array( __CLASS__, 'mark' ) );
		add_filter( 'rest_pre_dispatch', array( __CLASS__, 'route_gate' ), 10, 3 );
		foreach ( array( 'post', 'page' ) as $type ) {
			add_filter( "rest_pre_insert_{$type}", array( __CLASS__, 'content_gate' ), 10, 2 );
		}
		add_action( 'xmlrpc_call', array( __CLASS__, 'xmlrpc_gate' ) );
		add_action( 'admin_menu', array( __CLASS__, 'menu' ) );
	}

	public static function mark() {
		self::$app = true;
	}

	private static function today() {
		$t = new DateTime( 'now', new DateTimeZone( 'Asia/Tokyo' ) );
		return $t->format( 'Y-m-d' );
	}

	private static function log( $what, $ok, $why = '' ) {
		$log   = get_option( self::LOG_OPT, array() );
		$log[] = array( 't' => current_time( 'mysql' ), 'what' => $what, 'ok' => $ok ? 1 : 0, 'why' => $why );
		if ( count( $log ) > self::LOG_KEEP ) {
			$log = array_slice( $log, -self::LOG_KEEP );
		}
		update_option( self::LOG_OPT, $log, false );
	}

	private static function deny( $what, $why ) {
		self::log( $what, false, $why );
		return new WP_Error( 'ichigyo_write_gate', 'ICHIGYO 書き込みの門：' . $why, array( 'status' => 403 ) );
	}

	/** 1. プラグイン・テーマ・設定・ユーザーなどへの書き込みを断る */
	public static function route_gate( $result, $server, $request ) {
		if ( ! self::$app || 'GET' === $request->get_method() || 'HEAD' === $request->get_method() || 'OPTIONS' === $request->get_method() ) {
			return $result;
		}
		$route = $request->get_route();
		foreach ( self::$allow_routes as $ok ) {
			if ( 0 === strpos( $route, $ok ) ) {
				if ( 'DELETE' === $request->get_method() && 0 !== strpos( $route, '/wp/v2/media' ) ) {
					return self::deny( $route, '記事・ページの削除は、アプリケーションパスワードではできません（消すときは管理画面で本人が消す）' );
				}
				return $result;
			}
		}
		return self::deny( $route, 'この場所（' . $route . '）には、アプリケーションパスワードでは書きこめません。プラグイン・テーマ・設定・ユーザーは、管理画面で本人が変える' );
	}

	/** XML-RPC はアプリケーションパスワードでは使わせない（REST の門を回りこめないように） */
	public static function xmlrpc_gate( $method ) {
		if ( self::$app ) {
			self::log( 'xmlrpc ' . $method, false, 'XML-RPC は使えません' );
			wp_die( 'ICHIGYO 書き込みの門：XML-RPC は、アプリケーションパスワードでは使えません', '', array( 'response' => 403 ) );
		}
	}

	private static function counts( $h ) {
		$c = array();
		$n = preg_match_all( '/<!--\s*wp:loos\/balloon\b|<!--\s*wp:cocoon-blocks\/balloon[\w-]*\b/i', $h );
		if ( ! $n ) {
			$n = preg_match_all( '/<div[^>]*class="[^"]*\b(?:swell-block-balloon|c-balloon|speech-wrap)\b/i', $h );
		}
		$c['吹き出し'] = $n;
		$n = preg_match_all( '/<!--\s*wp:list(?:\s|-->)/i', $h );
		$c['箇条書き'] = $n ? $n : preg_match_all( '/<(?:ul|ol)\b/i', $h );
		$n = preg_match_all( '/<!--\s*wp:table\b|<!--\s*wp:flexible-table-block\/table\b/i', $h );
		$c['表'] = $n ? $n : preg_match_all( '/<table\b/i', $h );
		$c['画像'] = preg_match_all( '/<img\b/i', $h );
		return $c;
	}

	private static function url_ok( $src, $list ) {
		$src = trim( html_entity_decode( $src, ENT_QUOTES ) );
		if ( 0 === strpos( $src, '//' ) ) {
			$src = 'https:' . $src;
		}
		$p = wp_parse_url( $src );
		if ( empty( $p['scheme'] ) || 'https' !== $p['scheme'] || empty( $p['host'] ) ) {
			return false;
		}
		$where = strtolower( $p['host'] . ( isset( $p['path'] ) ? $p['path'] : '' ) );
		foreach ( $list as $ok ) {
			if ( 0 === strpos( $where, $ok ) ) {
				return true;
			}
		}
		return false;
	}

	/** 本文の中の危ない物（新しく入った物を比べるため、正規化した文字列の一覧で返す） */
	private static function danger( $h ) {
		$out = array();
		if ( preg_match_all( '/<script\b[^>]*>.*?<\/script\s*>|<script\b[^>]*\/?>/is', $h, $m ) ) {
			foreach ( $m[0] as $t ) {
				if ( preg_match( '/^<script\b([^>]*)>\s*(?:<\/script\s*>)?$/is', trim( $t ), $s ) && preg_match( '/\bsrc\s*=\s*["\']([^"\']+)/i', $s[1], $u ) ) {
					$src = trim( html_entity_decode( $u[1], ENT_QUOTES ) );
					$src = 0 === strpos( $src, '//' ) ? 'https:' . $src : $src;
					$p   = wp_parse_url( $src );
					if ( ! empty( $p['scheme'] ) && 'https' === $p['scheme'] && in_array( strtolower( $p['host'] . ( isset( $p['path'] ) ? $p['path'] : '' ) ), self::$allow_script, true ) ) {
						continue;
					}
				}
				$out[] = 'スクリプト ' . $t;
			}
		}
		if ( preg_match_all( '/<iframe\b[^>]*>/i', $h, $m ) ) {
			foreach ( $m[0] as $t ) {
				if ( preg_match( '/\bsrc\s*=\s*["\']([^"\']+)/i', $t, $u ) && self::url_ok( $u[1], self::$allow_frame ) ) {
					continue;
				}
				$out[] = '埋め込み枠 ' . $t;
			}
		}
		$rx = array(
			'フォーム'      => '/<form\b[^>]*>/i',
			'object・embed' => '/<(?:object|embed|applet)\b[^>]*>/i',
			'meta・base・link' => '/<(?:meta|base|link)\b[^>]*>/i',
			'動きの属性'    => '/<[a-z][^>]*?\son[a-z]+\s*=\s*(?:"[^"]*"|\'[^\']*\'|[^\s>]+)[^>]*>/i',
			'javascript:'   => '/(?:href|src|action|formaction|data)\s*=\s*["\']?\s*(?:javascript|vbscript|data\s*:\s*text\/html)\s*:?/i',
			'外を読む style' => '/<style\b[^>]*>(?:(?!<\/style).)*?(?:@import|url\s*\(\s*["\']?(?:https?:)?\/\/|expression\s*\()(?:(?!<\/style).)*?<\/style\s*>/is',
		);
		foreach ( $rx as $name => $r ) {
			if ( preg_match_all( $r, $h, $m ) ) {
				foreach ( $m[0] as $t ) {
					$out[] = $name . ' ' . $t;
				}
			}
		}
		return array_map(
			function ( $x ) {
				return strtolower( trim( preg_replace( '/\s+/', ' ', html_entity_decode( $x, ENT_QUOTES ) ) ) );
			},
			$out
		);
	}

	private static function bump( $key ) {
		$c = get_option( self::COUNT_OPT, array() );
		$d = self::today();
		if ( ! isset( $c['day'] ) || $c['day'] !== $d ) {
			$c = array( 'day' => $d );
		}
		$c[ $key ] = isset( $c[ $key ] ) ? $c[ $key ] + 1 : 1;
		update_option( self::COUNT_OPT, $c, false );
		return $c[ $key ];
	}

	private static function used( $key ) {
		$c = get_option( self::COUNT_OPT, array() );
		return ( isset( $c['day'] ) && $c['day'] === self::today() && isset( $c[ $key ] ) ) ? (int) $c[ $key ] : 0;
	}

	/** 2〜4. 記事・ページの書き込みの中身を確かめる */
	public static function content_gate( $prepared, $request ) {
		if ( ! self::$app ) {
			return $prepared;
		}
		$id      = isset( $prepared->ID ) ? (int) $prepared->ID : 0;
		$old     = $id ? get_post( $id ) : null;
		$old_raw = $old ? (string) $old->post_content : '';
		$what    = ( $id ? '更新 ' . $id : '新規' ) . ( isset( $prepared->post_title ) ? ' ' . wp_strip_all_tags( $prepared->post_title ) : '' );
		$has_new = isset( $prepared->post_content );
		$new_raw = $has_new ? (string) $prepared->post_content : $old_raw;

		if ( $has_new ) {
			// 新しく入った危ない物（元の記事に同じ物が有れば数えない）
			$have = array_count_values( self::danger( $old_raw ) );
			$bad  = array();
			foreach ( self::danger( $new_raw ) as $d ) {
				if ( ! empty( $have[ $d ] ) ) {
					$have[ $d ]--;
					continue;
				}
				$bad[] = $d;
			}
			if ( $bad ) {
				return self::deny( $what, '本文に、新しくスクリプト・知らない埋め込み枠・フォームなどが入っています（' . count( $bad ) . '件：' . mb_substr( $bad[0], 0, 80 ) . '）' );
			}
			// 公開中の記事・ページで、吹き出し・箇条書き・表・画像が減る書き込みは断る（前の版に戻すときだけ通す）
			if ( $old && 'publish' === $old->post_status && $new_raw !== $old_raw ) {
				$co   = self::counts( $old_raw );
				$cn   = self::counts( $new_raw );
				$lost = array();
				foreach ( $co as $k => $v ) {
					if ( $cn[ $k ] < $v ) {
						$lost[] = $k . ' ' . $v . '→' . $cn[ $k ];
					}
				}
				if ( $lost && ! self::is_revision( $id, $new_raw ) ) {
					return self::deny( $what, '公開中の記事の ' . implode( '・', $lost ) . ' が減ります。消さずに、中身や言い回しを変えて直す' );
				}
			}
		}
		// 1日の上限（公開中の記事の書きかえ・新しい記事）
		if ( $old && 'publish' === $old->post_status ) {
			if ( self::used( 'update' ) >= self::CAP_UPDATE ) {
				return self::deny( $what, '今日は公開中の記事・ページをもう ' . self::CAP_UPDATE . '回 書きかえています（1日の上限）' );
			}
			self::bump( 'update' );
		} elseif ( ! $id ) {
			if ( self::used( 'create' ) >= self::CAP_CREATE ) {
				return self::deny( $what, '今日は新しい記事・ページをもう ' . self::CAP_CREATE . '本 作っています（1日の上限）' );
			}
			self::bump( 'create' );
		}
		self::log( $what, true );
		return $prepared;
	}

	private static function is_revision( $id, $raw ) {
		foreach ( wp_get_post_revisions( $id, array( 'posts_per_page' => 50 ) ) as $r ) {
			if ( (string) $r->post_content === $raw ) {
				return true;
			}
		}
		return false;
	}

	public static function menu() {
		add_management_page( 'ICHIGYO 書き込みの門', 'ICHIGYO 書き込みの門', 'manage_options', 'ichigyo-write-gate', array( __CLASS__, 'page' ) );
	}

	public static function page() {
		$log = array_reverse( get_option( self::LOG_OPT, array() ) );
		echo '<div class="wrap"><h1>ICHIGYO 書き込みの門</h1>';
		echo '<p>アプリケーションパスワードからの書き込みの記録です（新しい順・最大' . (int) self::LOG_KEEP . '件）。「断った」の行は、AI の道具が書こうとして止めた書き込みです。</p>';
		echo '<p>今日：公開中の記事の書きかえ ' . (int) self::used( 'update' ) . '/' . (int) self::CAP_UPDATE . '回、新しい記事 ' . (int) self::used( 'create' ) . '/' . (int) self::CAP_CREATE . '本</p>';
		echo '<table class="widefat striped"><thead><tr><th>日時</th><th>書き込み</th><th>結果</th><th>わけ</th></tr></thead><tbody>';
		foreach ( $log as $r ) {
			echo '<tr><td>' . esc_html( $r['t'] ) . '</td><td>' . esc_html( $r['what'] ) . '</td><td>' . ( $r['ok'] ? '通した' : '<strong>断った</strong>' ) . '</td><td>' . esc_html( $r['why'] ) . '</td></tr>';
		}
		echo '</tbody></table></div>';
	}
}

Ichigyo_Write_Gate::init();
