<?php
/**
 * Plugin Name:       Uptown Fix It — Lead Form
 * Description:       Homepage callback form: stores every lead, emails the office, and creates an Odoo CRM lead. Fail-open by design.
 * Version:           1.1.0
 * Author:            Telson
 * License:           GPL-2.0-or-later
 * Text Domain:       uf-lead-form
 */

if ( ! defined( 'ABSPATH' ) ) { exit; }

define( 'UF_LEADS_DB_VERSION', '1.2.0' );
define( 'UF_LEADS_OPTION', 'uf_leads_settings' );

/* Default scam phrases. One per line in Settings → Spam.
 * These are solicitation patterns aimed at a small service business, not
 * customer words: a real customer asks about a job, not about "synergy". */
function uf_leads_default_words() {
	return implode( "\n", array(
		'synergy',
		'private group',
		'backing',
		'regulations',
		'right person to talk to',
		'we noticed your',
		'we came across your',
		'merchant services',
		'business funding',
		'small business loan',
		'rank higher on google',
		'google listing',
		'seo services',
		'web design services',
		'lead generation',
	) );
}

/* Street addresses that are mail drops or registered-agent fronts, never a
 * Chicago home or rental. Lowercase, no punctuation. */
function uf_leads_default_addresses() {
	return implode( "\n", array(
		'228 park ave s',
		'600 n broad st',
		'1201 orange st',
		'8 the green',
	) );
}

/* -------------------------------------------------------------------------
 * 1. Settings
 * ---------------------------------------------------------------------- */

function uf_leads_defaults() {
	return array(
		'notify_email'      => 'service@uptownfixit.com',
		'odoo_url'          => 'https://odoo.example.com/uptownfixit/lead',
		'odoo_token'        => '',
		'odoo_enabled'      => 1,
		'turnstile_site'    => '',
		'turnstile_secret'  => '',
		'smtp_enabled'      => 1,
		'smtp_host'         => 'smtppro.zoho.com',
		'smtp_port'         => 587,
		'smtp_user'         => 'service@example.com',
		'smtp_pass'         => '',
		'smtp_from'         => 'service@uptownfixit.com',
		'smtp_from_name'    => 'Uptown Fix It',
		'spam_enabled'      => 1,
		'spam_threshold'    => 5,
		'spam_words'        => '',
		'spam_addresses'    => '',
	);
}

function uf_leads_settings() {
	$saved = get_option( UF_LEADS_OPTION, array() );
	if ( ! is_array( $saved ) ) { $saved = array(); }
	return wp_parse_args( $saved, uf_leads_defaults() );
}

/* -------------------------------------------------------------------------
 * 2. Table
 * ---------------------------------------------------------------------- */

function uf_leads_table() {
	global $wpdb;
	return $wpdb->prefix . 'uf_leads';
}

function uf_leads_install() {
	global $wpdb;
	$table   = uf_leads_table();
	$charset = $wpdb->get_charset_collate();

	$sql = "CREATE TABLE {$table} (
		id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
		created_at DATETIME NOT NULL,
		service_type VARCHAR(40) NOT NULL DEFAULT '',
		full_name VARCHAR(120) NOT NULL DEFAULT '',
		email VARCHAR(190) NOT NULL DEFAULT '',
		phone VARCHAR(40) NOT NULL DEFAULT '',
		address VARCHAR(200) NOT NULL DEFAULT '',
		message TEXT NULL,
		sms_ok TINYINT(1) NOT NULL DEFAULT 0,
		source_url VARCHAR(255) NOT NULL DEFAULT '',
		referrer VARCHAR(255) NOT NULL DEFAULT '',
		utm TEXT NULL,
		ip_hash CHAR(64) NOT NULL DEFAULT '',
		user_agent VARCHAR(255) NOT NULL DEFAULT '',
		status VARCHAR(20) NOT NULL DEFAULT 'new',
		mail_sent TINYINT(1) NOT NULL DEFAULT 0,
		odoo_id VARCHAR(40) NOT NULL DEFAULT '',
		odoo_result VARCHAR(255) NOT NULL DEFAULT '',
		turnstile_state VARCHAR(24) NOT NULL DEFAULT '',
		spam_score TINYINT UNSIGNED NOT NULL DEFAULT 0,
		spam_reasons VARCHAR(255) NOT NULL DEFAULT '',
		PRIMARY KEY  (id),
		KEY created_at (created_at),
		KEY status (status)
	) {$charset};";

	require_once ABSPATH . 'wp-admin/includes/upgrade.php';
	dbDelta( $sql );
	update_option( 'uf_leads_db_version', UF_LEADS_DB_VERSION );
}
register_activation_hook( __FILE__, 'uf_leads_install' );

add_action( 'plugins_loaded', function () {
	if ( get_option( 'uf_leads_db_version' ) !== UF_LEADS_DB_VERSION ) {
		uf_leads_install();
	}
} );

/* -------------------------------------------------------------------------
 * 3. SMTP (applies site-wide when enabled)
 * ---------------------------------------------------------------------- */

add_action( 'phpmailer_init', function ( $phpmailer ) {
	$s = uf_leads_settings();
	if ( empty( $s['smtp_enabled'] ) || empty( $s['smtp_host'] ) || empty( $s['smtp_pass'] ) ) {
		return;
	}
	$phpmailer->isSMTP();
	$phpmailer->Host       = $s['smtp_host'];
	$phpmailer->Port       = (int) $s['smtp_port'];
	$phpmailer->SMTPAuth   = true;
	$phpmailer->Username   = $s['smtp_user'];
	$phpmailer->Password   = $s['smtp_pass'];
	$phpmailer->SMTPSecure = 'tls';
	$phpmailer->SMTPAutoTLS = true;
	$phpmailer->Timeout    = 20;
	if ( ! empty( $s['smtp_from'] ) ) {
		$phpmailer->setFrom( $s['smtp_from'], $s['smtp_from_name'] ?: 'Uptown Fix It' );
	}
}, 20 );

add_filter( 'wp_mail_from', function ( $email ) {
	$s = uf_leads_settings();
	return ! empty( $s['smtp_from'] ) ? $s['smtp_from'] : $email;
} );

add_filter( 'wp_mail_from_name', function ( $name ) {
	$s = uf_leads_settings();
	return ! empty( $s['smtp_from_name'] ) ? $s['smtp_from_name'] : $name;
} );

/* -------------------------------------------------------------------------
 * 3b. Spam scoring
 *
 * Nothing here blocks a submission. A scored submission is still stored and
 * still reaches Odoo — it just lands in the folded "Spam" stage and does not
 * email the office. A real customer caught by mistake is one click from the
 * pipeline and never lost.
 * ---------------------------------------------------------------------- */

function uf_leads_spam_lists() {
	$s     = uf_leads_settings();
	$words = trim( (string) $s['spam_words'] );
	$addrs = trim( (string) $s['spam_addresses'] );
	if ( '' === $words ) { $words = uf_leads_default_words(); }
	if ( '' === $addrs ) { $addrs = uf_leads_default_addresses(); }

	$wa = array();
	foreach ( preg_split( '/\R/', $words ) as $w ) {
		$w = trim( mb_strtolower( $w ) );
		if ( '' !== $w ) { $wa[] = $w; }
	}
	$aa = array();
	foreach ( preg_split( '/\R/', $addrs ) as $a ) {
		$a = trim( mb_strtolower( $a ) );
		if ( '' !== $a ) { $aa[] = $a; }
	}
	return array( $wa, $aa );
}

function uf_leads_spam_check( $data ) {
	$s = uf_leads_settings();
	if ( empty( $s['spam_enabled'] ) ) {
		return array( 'score' => 0, 'reasons' => array(), 'is_spam' => false );
	}

	list( $words, $addrs ) = uf_leads_spam_lists();
	$score = 0;
	$why   = array();

	// 1. Posted straight to the REST route with no Turnstile token. A browser
	//    running the form almost always gets one; a script never does.
	if ( isset( $data['turnstile_state'] ) && 'none-allowed' === $data['turnstile_state'] ) {
		$score += 3;
		$why[]  = 'no turnstile token';
	}

	// 2. Solicitation language. Two hits max — one unlucky phrase is not spam.
	$msg    = mb_strtolower( (string) $data['message'] );
	$hits   = array();
	foreach ( $words as $w ) {
		if ( '' !== $w && false !== mb_strpos( $msg, $w ) ) { $hits[] = $w; }
	}
	if ( $hits ) {
		$score += min( 4, 2 * count( $hits ) );
		$why[]  = 'phrases: ' . implode( ', ', array_slice( $hits, 0, 3 ) );
	}

	// 3. Mail-drop or registered-agent street address.
	$addr = mb_strtolower( (string) $data['address'] );
	$addr = preg_replace( '/[^a-z0-9 ]+/', ' ', $addr );
	$addr = trim( preg_replace( '/\s+/', ' ', $addr ) );
	foreach ( $addrs as $a ) {
		if ( '' !== $a && false !== mb_strpos( $addr, $a ) ) {
			$score += 3;
			$why[]  = 'mail-drop address';
			break;
		}
	}

	// 4. Throwaway brand domain: a subdomain in front of a cheap TLD.
	$email = mb_strtolower( (string) $data['email'] );
	$parts = explode( '@', $email );
	if ( count( $parts ) === 2 && $parts[1] ) {
		$host = $parts[1];
		$tld  = substr( $host, (int) strrpos( $host, '.' ) + 1 );
		if ( in_array( $tld, array( 'co', 'xyz', 'top', 'info', 'biz', 'online', 'site', 'shop', 'click', 'icu' ), true ) ) {
			$score += 1;
			$why[]  = 'tld .' . $tld;
		}
		$sub = explode( '.', $host )[0];
		if ( in_array( $sub, array( 'team', 'info', 'mail', 'contact', 'sales', 'hello', 'office' ), true ) ) {
			$score += 2;
			$why[]  = 'subdomain ' . $sub . '.';
		}
	}

	// 5. The same phone number already used by a different name/email.
	$digits = preg_replace( '/\D/', '', (string) $data['phone'] );
	if ( strlen( $digits ) >= 10 ) {
		global $wpdb;
		$tail = substr( $digits, -10 );
		$prev = $wpdb->get_var( $wpdb->prepare(
			'SELECT COUNT(*) FROM ' . uf_leads_table() . ' WHERE phone LIKE %s AND email <> %s',
			'%' . $tail,
			(string) $data['email']
		) );
		if ( (int) $prev > 0 ) {
			$score += 3;
			$why[]  = 'repeat phone';
		}
	}

	// 6. Says nothing about any service we perform.
	if ( mb_strlen( $msg ) > 0 ) {
		$service_words = array( 'mount', 'tv', 'shelf', 'shelv', 'drywall', 'patch', 'paint', 'install', 'repair', 'fix', 'hang', 'assembl', 'furniture', 'door', 'lock', 'curtain', 'blind', 'light', 'faucet', 'toilet', 'caulk', 'anchor', 'secur', 'mov', 'box', 'picture', 'mirror', 'closet', 'trim', 'baseboard', 'tile', 'grout', 'leak', 'squeak', 'bolt', 'screw', 'drill', 'wall' );
		$found = false;
		foreach ( $service_words as $sw ) {
			if ( false !== mb_strpos( $msg, $sw ) ) { $found = true; break; }
		}
		if ( ! $found ) {
			$score += 1;
			$why[]  = 'no service word';
		}
	}

	$threshold = max( 1, (int) $s['spam_threshold'] );
	return array(
		'score'   => $score,
		'reasons' => $why,
		'is_spam' => ( $score >= $threshold ),
	);
}

/* -------------------------------------------------------------------------
 * 4. REST endpoint
 * ---------------------------------------------------------------------- */

add_action( 'rest_api_init', function () {
	register_rest_route( 'uf/v1', '/lead', array(
		'methods'             => 'POST',
		'callback'            => 'uf_leads_handle_submission',
		'permission_callback' => '__return_true',
	) );
	register_rest_route( 'uf/v1', '/health', array(
		'methods'             => 'GET',
		'callback'            => function () {
			$s = uf_leads_settings();
			return array(
				'ok'        => true,
				'plugin'    => 'uf-lead-form',
				'turnstile' => ! empty( $s['turnstile_secret'] ),
				'smtp'      => ! empty( $s['smtp_pass'] ),
				'odoo'      => ! empty( $s['odoo_token'] ) && ! empty( $s['odoo_enabled'] ),
			);
		},
		'permission_callback' => '__return_true',
	) );
} );

function uf_leads_client_ip() {
	$ip = isset( $_SERVER['REMOTE_ADDR'] ) ? $_SERVER['REMOTE_ADDR'] : '';
	if ( ! empty( $_SERVER['HTTP_CF_CONNECTING_IP'] ) ) {
		$ip = $_SERVER['HTTP_CF_CONNECTING_IP'];
	} elseif ( ! empty( $_SERVER['HTTP_X_FORWARDED_FOR'] ) ) {
		$parts = explode( ',', $_SERVER['HTTP_X_FORWARDED_FOR'] );
		$ip    = trim( $parts[0] );
	}
	return sanitize_text_field( $ip );
}

function uf_leads_handle_submission( WP_REST_Request $req ) {
	$params = $req->get_json_params();
	if ( empty( $params ) ) {
		$params = $req->get_params();
	}

	// Honeypot: bots fill it, humans never see it.
	if ( ! empty( $params['website'] ) ) {
		return new WP_REST_Response( array( 'ok' => true ), 200 );
	}

	$ip   = uf_leads_client_ip();
	$hash = hash( 'sha256', $ip . '|' . ( defined( 'AUTH_SALT' ) ? AUTH_SALT : 'uf' ) );

	// Rate limit: 1 submission / 20s and 6 / hour per IP.
	$key_recent = 'uf_l_recent_' . substr( $hash, 0, 20 );
	if ( get_transient( $key_recent ) ) {
		return new WP_REST_Response( array( 'ok' => false, 'error' => 'Just a moment — give it 20 seconds and try again.' ), 429 );
	}
	$key_hour = 'uf_l_hour_' . substr( $hash, 0, 20 );
	$count    = (int) get_transient( $key_hour );
	if ( $count >= 6 ) {
		return new WP_REST_Response( array( 'ok' => false, 'error' => 'Too many submissions from this connection. Please call or text instead.' ), 429 );
	}

	// Turnstile.
	$s = uf_leads_settings();
	$turnstile_state = 'off';
	if ( ! empty( $s['turnstile_secret'] ) ) {
		$token = isset( $params['turnstile'] ) ? sanitize_text_field( $params['turnstile'] ) : '';

		if ( empty( $token ) || strlen( $token ) > 2048 ) {
			// No token: usually a bot, occasionally a browser Turnstile could not
			// challenge. Accept the second case at a hard throttle rather than
			// lose a real customer. One submission per hour per IP.
			$key_tl = 'uf_l_tl_' . substr( $hash, 0, 20 );
			$tl      = (int) get_transient( $key_tl );
			if ( $tl >= 5 ) {
				return new WP_REST_Response( array( 'ok' => false, 'error' => 'Please call or text (872) 215-2194 — we could not verify this request.' ), 429 );
			}
			set_transient( $key_tl, $tl + 1, HOUR_IN_SECONDS );
			$turnstile_state = 'none-allowed';
			error_log( 'uf-lead-form: accepted a tokenless submission (throttled) from ' . substr( $hash, 0, 12 ) );
		} else {
			$verify = wp_remote_post( 'https://challenges.cloudflare.com/turnstile/v0/siteverify', array(
				'timeout' => 10,
				'body'    => array(
					'secret'   => $s['turnstile_secret'],
					'response' => $token,
					'remoteip' => $ip,
				),
			) );
			$ok      = false;
			$why     = 'no response';
			$allowed = array( 'uptownfixit.com', 'www.uptownfixit.com' );
			if ( ! is_wp_error( $verify ) ) {
				$body = json_decode( wp_remote_retrieve_body( $verify ), true );
				if ( empty( $body['success'] ) ) {
					$why = 'verify failed: ' . implode( ',', (array) ( $body['error-codes'] ?? array() ) );
				} elseif ( isset( $body['action'] ) && 'lead' !== $body['action'] ) {
					$why = 'action mismatch: ' . $body['action'];
				} elseif ( empty( $body['hostname'] ) || ! in_array( $body['hostname'], $allowed, true ) ) {
					$why = 'hostname mismatch: ' . ( $body['hostname'] ?? 'none' );
				} else {
					$ok = true;
					$turnstile_state = 'passed';
				}
			} else {
				// Transport failure is not the visitor's fault: the honeypot and rate
				// limit still stand, and a lost customer is worse than a spam message.
				$why             = 'siteverify unreachable — allowed on transport error';
				$ok              = true;
				$turnstile_state = 'unreachable-allowed';
			}
			if ( ! $ok ) {
				error_log( 'uf-lead-form turnstile reject: ' . $why );
				return new WP_REST_Response( array( 'ok' => false, 'error' => 'Spam check failed. Please reload and try again.' ), 400 );
			}
		}
	}

	// Validate.
	$service = isset( $params['service_type'] ) ? sanitize_text_field( $params['service_type'] ) : '';
	$name    = isset( $params['full_name'] ) ? sanitize_text_field( $params['full_name'] ) : '';
	$email   = isset( $params['email'] ) ? sanitize_email( $params['email'] ) : '';
	$phone   = isset( $params['phone'] ) ? sanitize_text_field( $params['phone'] ) : '';
	$address = isset( $params['address'] ) ? sanitize_text_field( $params['address'] ) : '';
	$message = isset( $params['message'] ) ? sanitize_textarea_field( $params['message'] ) : '';
	$sms_ok  = ! empty( $params['sms_ok'] ) ? 1 : 0;

	$errors = array();
	if ( ! in_array( $service, array( 'Home', 'Rental or business' ), true ) ) { $errors[] = 'service type'; }
	if ( mb_strlen( $name ) < 2 ) { $errors[] = 'name'; }
	if ( ! is_email( $email ) ) { $errors[] = 'email'; }
	if ( preg_match_all( '/\d/', $phone ) < 7 ) { $errors[] = 'phone'; }
	if ( mb_strlen( $address ) < 2 ) { $errors[] = 'address'; }
	if ( mb_strlen( $message ) > 600 ) { $message = mb_substr( $message, 0, 600 ); }

	if ( $errors ) {
		return new WP_REST_Response( array(
			'ok'    => false,
			'error' => 'Please check these fields: ' . implode( ', ', $errors ) . '.',
		), 400 );
	}

	set_transient( $key_recent, 1, 20 );
	set_transient( $key_hour, $count + 1, HOUR_IN_SECONDS );

	// Score it. Never rejects — decides whether it emails and where it lands.
	$spam = uf_leads_spam_check( array(
		'name'            => $name,
		'email'           => $email,
		'phone'           => $phone,
		'address'         => $address,
		'message'         => $message,
		'turnstile_state' => $turnstile_state,
	) );

	$utm = isset( $params['utm'] ) ? $params['utm'] : '';
	if ( is_array( $utm ) ) {
		$utm = wp_json_encode( $utm );
	}
	$utm = substr( sanitize_text_field( (string) $utm ), 0, 2000 );

	$row = array(
		'created_at'   => current_time( 'mysql' ),
		'service_type' => $service,
		'full_name'    => $name,
		'email'        => $email,
		'phone'        => $phone,
		'address'      => $address,
		'message'      => $message,
		'sms_ok'       => $sms_ok,
		'source_url'   => isset( $params['page_source'] ) ? esc_url_raw( $params['page_source'] ) : '',
		'referrer'     => isset( $params['referrer'] ) ? esc_url_raw( $params['referrer'] ) : '',
		'utm'          => $utm,
		'ip_hash'      => $hash,
		'user_agent'   => isset( $_SERVER['HTTP_USER_AGENT'] ) ? substr( sanitize_text_field( $_SERVER['HTTP_USER_AGENT'] ), 0, 250 ) : '',
		'status'          => $spam['is_spam'] ? 'spam' : 'new',
		'turnstile_state' => $turnstile_state,
		'spam_score'      => (int) $spam['score'],
		'spam_reasons'    => substr( implode( '; ', $spam['reasons'] ), 0, 255 ),
	);

	global $wpdb;
	$wpdb->insert( uf_leads_table(), $row );
	$lead_id = (int) $wpdb->insert_id;

	// Email notification — must never block the response for long.
	// Scored spam is stored and sent to Odoo's Spam stage, but does not email.
	$sent = 0;
	if ( empty( $spam['is_spam'] ) ) {
		$subject = sprintf( 'New lead: %s — %s', $name, $address );
		$body    = uf_leads_email_body( $row, $lead_id );
		$headers = array( 'Content-Type: text/html; charset=UTF-8', 'Reply-To: ' . $name . ' <' . $email . '>' );
		$sent    = wp_mail( $s['notify_email'], $subject, $body, $headers );
	}

	// Odoo CRM lead.
	$odoo_id     = '';
	$odoo_result = 'skipped';
	if ( ! empty( $s['odoo_enabled'] ) && ! empty( $s['odoo_url'] ) && ! empty( $s['odoo_token'] ) ) {
		$resp = wp_remote_post( $s['odoo_url'], array(
			'timeout' => 8,
			'headers' => array(
				'Content-Type' => 'application/json',
				'X-UF-Token'   => $s['odoo_token'],
			),
			'body'    => wp_json_encode( array(
				'name'         => $name,
				'email'        => $email,
				'phone'        => $phone,
				'service_type' => $service,
				'address'      => $address,
				'message'      => $message,
				'sms_ok'       => $sms_ok,
				'source_url'   => $row['source_url'],
				'referrer'     => $row['referrer'],
				'utm'          => $utm,
				'lead_id'      => $lead_id,
				'spam'         => ! empty( $spam['is_spam'] ),
				'spam_score'   => (int) $spam['score'],
				'spam_reasons' => implode( '; ', $spam['reasons'] ),
			) ),
		) );
		if ( is_wp_error( $resp ) ) {
			$odoo_result = 'error: ' . substr( $resp->get_error_message(), 0, 180 );
		} else {
			$code = (int) wp_remote_retrieve_response_code( $resp );
			$dec  = json_decode( wp_remote_retrieve_body( $resp ), true );
			if ( 200 === $code && ! empty( $dec['ok'] ) ) {
				$odoo_id     = isset( $dec['lead_id'] ) ? (string) $dec['lead_id'] : '';
				$odoo_result = 'created';
			} else {
				$odoo_result = 'http ' . $code;
			}
		}
	}

	$wpdb->update(
		uf_leads_table(),
		array(
			'mail_sent'   => $sent ? 1 : 0,
			'odoo_id'     => $odoo_id,
			'odoo_result' => substr( $odoo_result, 0, 250 ),
		),
		array( 'id' => $lead_id ),
		array( '%d', '%s', '%s' ),
		array( '%d' )
	);

	return new WP_REST_Response( array(
		'ok'      => true,
		'lead_id' => $lead_id,
		'mail'    => ! empty( $spam['is_spam'] ) ? 'skipped' : ( $sent ? 'sent' : 'failed' ),
		'odoo'    => $odoo_result,
	), 200 );
}

function uf_leads_email_body( $row, $id ) {
	$rows = array(
		'Service type' => $row['service_type'],
		'Name'         => $row['full_name'],
		'Phone'        => $row['phone'],
		'Email'        => $row['email'],
		'Address'      => $row['address'],
		'What'         => $row['message'] ?: '(not given)',
		'Text OK'      => $row['sms_ok'] ? 'yes' : 'no',
		'Came from'    => $row['source_url'],
		'Referrer'     => $row['referrer'] ?: '(direct)',
	);
	$html  = '<h2 style="font-family:sans-serif;color:#C25B28;margin:0 0 12px">New callback request</h2>';
	$html .= '<table cellpadding="6" cellspacing="0" style="font-family:sans-serif;font-size:14px;border-collapse:collapse">';
	foreach ( $rows as $k => $v ) {
		$html .= '<tr><td style="color:#666;vertical-align:top"><strong>' . esc_html( $k ) . '</strong></td><td>' . esc_html( $v ) . '</td></tr>';
	}
	$html .= '</table>';
	$html .= '<p style="font-family:sans-serif;font-size:13px;color:#888;margin-top:16px">Lead #' . (int) $id . ' · stored in WordPress and Odoo.</p>';
	return $html;
}

/* -------------------------------------------------------------------------
 * 5. Admin: Leads list + settings
 * ---------------------------------------------------------------------- */

add_action( 'admin_menu', function () {
	add_menu_page(
		'Leads', 'Leads', 'manage_options', 'uf-leads',
		'uf_leads_admin_page', 'dashicons-email-alt', 26
	);
	add_submenu_page( 'uf-leads', 'Lead Form Settings', 'Settings', 'manage_options', 'uf-leads-settings', 'uf_leads_settings_page' );
} );

function uf_leads_admin_page() {
	global $wpdb;
	$table = uf_leads_table();
	$show_all = isset( $_GET['show'] ) && 'all' === $_GET['show'];
	$where    = $show_all ? '' : " WHERE status <> 'spam'";
	$rows     = $wpdb->get_results( "SELECT * FROM {$table}{$where} ORDER BY id DESC LIMIT 200" );
	$spam_total = (int) $wpdb->get_var( "SELECT COUNT(*) FROM {$table} WHERE status = 'spam'" );
	echo '<div class="wrap"><h1>Leads</h1>';
	echo '<p>Every homepage form submission is stored here. If email or Odoo ever fails, the lead is still on this list.</p>';

	if ( isset( $_GET['mark'] ) && isset( $_GET['id'] ) && current_user_can( 'manage_options' ) ) {
		check_admin_referer( 'uf_mark' );
		$wpdb->update( $table, array( 'status' => sanitize_text_field( $_GET['mark'] ) ), array( 'id' => (int) $_GET['id'] ) );
		echo '<div class="notice notice-success"><p>Marked.</p></div>';
		$rows = $wpdb->get_results( "SELECT * FROM {$table}{$where} ORDER BY id DESC LIMIT 200" );
	}

	echo '<p>';
	if ( $spam_total ) {
		echo '<strong>' . (int) $spam_total . ' flagged as spam</strong> — stored, never emailed' . ( $show_all ? '. ' : ', hidden from this list. ' );
		echo $show_all
			? '<a href="' . esc_url( admin_url( 'admin.php?page=uf-leads' ) ) . '">hide spam</a>'
			: '<a href="' . esc_url( admin_url( 'admin.php?page=uf-leads&show=all' ) ) . '">show spam</a>';
	} else {
		echo '<span style="color:#666">No spam flagged yet.</span>';
	}
	echo '</p>';

	if ( ! $rows ) {
		echo '<p><em>' . ( $show_all ? 'No leads yet.' : 'No legitimate leads yet.' ) . '</em></p></div>';
		return;
	}

	echo '<table class="widefat striped"><thead><tr><th>#</th><th>When</th><th>Name</th><th>Contact</th><th>Type</th><th>Address</th><th>Job</th><th>Mail</th><th>Odoo</th><th>Status</th></tr></thead><tbody>';
	foreach ( $rows as $r ) {
		$done_url = wp_nonce_url( admin_url( 'admin.php?page=uf-leads&mark=done&id=' . $r->id ), 'uf_mark' );
		$new_url  = wp_nonce_url( admin_url( 'admin.php?page=uf-leads&mark=new&id=' . $r->id ), 'uf_mark' );
		$spam_url = wp_nonce_url( admin_url( 'admin.php?page=uf-leads&mark=spam&id=' . $r->id ), 'uf_mark' );
		$is_spam  = ( 'spam' === $r->status );
		echo '<tr' . ( $is_spam ? ' style="background:#fdf3f2"' : '' ) . '>';
		echo '<td>' . (int) $r->id . '</td>';
		echo '<td>' . esc_html( $r->created_at ) . '</td>';
		echo '<td><strong>' . esc_html( $r->full_name ) . '</strong>';
		if ( ! empty( $r->spam_score ) ) {
			echo '<br><span style="color:#888;font-size:12px">score ' . (int) $r->spam_score;
			if ( ! empty( $r->spam_reasons ) ) { echo ' · ' . esc_html( $r->spam_reasons ); }
			echo '</span>';
		}
		echo '</td>';
		echo '<td>' . esc_html( $r->phone ) . '<br><a href="mailto:' . esc_attr( $r->email ) . '">' . esc_html( $r->email ) . '</a></td>';
		echo '<td>' . esc_html( $r->service_type ) . '</td>';
		echo '<td>' . esc_html( $r->address ) . '</td>';
		echo '<td>' . esc_html( wp_trim_words( $r->message, 12 ) ) . '</td>';
		echo '<td>' . ( $r->mail_sent ? '✓' : ( $is_spam ? '<span style="color:#888">skipped</span>' : '<span style="color:#b3261e">✗</span>' ) ) . '</td>';
		echo '<td>' . esc_html( $r->odoo_id ? '#' . $r->odoo_id : $r->odoo_result ) . '</td>';
		if ( 'done' === $r->status ) {
			echo '<td>✓ done</td>';
		} elseif ( $is_spam ) {
			echo '<td><strong style="color:#b3261e">⚠ spam</strong><br><a href="' . esc_url( $new_url ) . '">not spam</a> · <a href="' . esc_url( $done_url ) . '">done</a></td>';
		} else {
			echo '<td><a href="' . esc_url( $done_url ) . '">mark done</a> · <a href="' . esc_url( $spam_url ) . '">spam</a></td>';
		}
		echo '</tr>';
	}
	echo '</tbody></table></div>';
}

function uf_leads_settings_page() {
	if ( ! current_user_can( 'manage_options' ) ) { return; }
	$s = uf_leads_settings();

	if ( isset( $_POST['uf_leads_save'] ) && check_admin_referer( 'uf_leads_save' ) ) {
		$fields = array(
			'notify_email', 'odoo_url', 'odoo_token', 'turnstile_site', 'turnstile_secret',
			'smtp_host', 'smtp_user', 'smtp_pass', 'smtp_from', 'smtp_from_name',
		);
		foreach ( $fields as $f ) {
			if ( isset( $_POST[ $f ] ) ) {
				$s[ $f ] = sanitize_text_field( wp_unslash( $_POST[ $f ] ) );
			}
		}
		$s['smtp_port']    = isset( $_POST['smtp_port'] ) ? (int) $_POST['smtp_port'] : 587;
		$s['odoo_enabled'] = isset( $_POST['odoo_enabled'] ) ? 1 : 0;
		$s['smtp_enabled'] = isset( $_POST['smtp_enabled'] ) ? 1 : 0;

		$s['spam_enabled']   = isset( $_POST['spam_enabled'] ) ? 1 : 0;
		$s['spam_threshold'] = isset( $_POST['spam_threshold'] ) ? max( 1, min( 30, (int) $_POST['spam_threshold'] ) ) : 5;
		$s['spam_words']     = isset( $_POST['spam_words'] ) ? sanitize_textarea_field( wp_unslash( $_POST['spam_words'] ) ) : '';
		$s['spam_addresses'] = isset( $_POST['spam_addresses'] ) ? sanitize_textarea_field( wp_unslash( $_POST['spam_addresses'] ) ) : '';
		update_option( UF_LEADS_OPTION, $s );
		echo '<div class="notice notice-success"><p>Saved.</p></div>';
	}

	echo '<div class="wrap"><h1>Lead Form Settings</h1><form method="post">';
	wp_nonce_field( 'uf_leads_save' );
	echo '<h2>Notifications</h2><table class="form-table">';
	echo '<tr><th>Send leads to</th><td><input type="email" name="notify_email" value="' . esc_attr( $s['notify_email'] ) . '" class="regular-text"></td></tr>';

	echo '</table><h2>Odoo</h2><table class="form-table">';
	echo '<tr><th>Create Odoo lead</th><td><label><input type="checkbox" name="odoo_enabled" ' . checked( 1, $s['odoo_enabled'], false ) . '> Enabled</label></td></tr>';
	echo '<tr><th>Endpoint</th><td><input type="url" name="odoo_url" value="' . esc_attr( $s['odoo_url'] ) . '" class="large-text"></td></tr>';
	echo '<tr><th>Shared token</th><td><input type="text" name="odoo_token" value="' . esc_attr( $s['odoo_token'] ) . '" class="large-text"><p class="description">Must match the token configured in the Odoo addon.</p></td></tr>';

	echo '</table><h2>Spam (Cloudflare Turnstile)</h2><table class="form-table">';
	echo '<tr><th>Site key</th><td><input type="text" name="turnstile_site" value="' . esc_attr( $s['turnstile_site'] ) . '" class="large-text"></td></tr>';
	echo '<tr><th>Secret key</th><td><input type="text" name="turnstile_secret" value="' . esc_attr( $s['turnstile_secret'] ) . '" class="large-text"><p class="description">Leave both blank to disable the check (honeypot and rate limit still apply).</p></td></tr>';

	echo '</table><h2>Spam scoring</h2><table class="form-table">';
	echo '<tr><th>Score submissions</th><td><label><input type="checkbox" name="spam_enabled" ' . checked( 1, $s['spam_enabled'], false ) . '> Enabled</label><p class="description">Nothing is ever rejected. A submission that scores at or above the threshold is stored, is <em>not</em> emailed, and lands in Odoo\'s folded “Spam” stage.</p></td></tr>';
	echo '<tr><th>Threshold</th><td><input type="number" name="spam_threshold" value="' . (int) $s['spam_threshold'] . '" min="1" max="30" style="width:80px"><p class="description">Default 5. Lower = stricter. A posted-with-no-Turnstile-token entry is 3 on its own.</p></td></tr>';
	echo '<tr><th>Scam phrases</th><td><textarea name="spam_words" rows="10" class="large-text code" placeholder="' . esc_attr( uf_leads_default_words() ) . '">' . esc_textarea( (string) $s['spam_words'] ) . '</textarea><p class="description">One per line, matched case-insensitively against the message. Leave blank to use the default list. Two hits max out at 4 points.</p></td></tr>';
	echo '<tr><th>Mail-drop addresses</th><td><textarea name="spam_addresses" rows="5" class="large-text code" placeholder="' . esc_attr( uf_leads_default_addresses() ) . '">' . esc_textarea( (string) $s['spam_addresses'] ) . '</textarea><p class="description">One per line. A street address that is a mail drop or registered-agent front, never a home. Worth 3 points.</p></td></tr>';
	echo '</table>';

	echo '<h2>Sending mail (SMTP)</h2><table class="form-table">';
	echo '<tr><th>Use SMTP</th><td><label><input type="checkbox" name="smtp_enabled" ' . checked( 1, $s['smtp_enabled'], false ) . '> Enabled</label></td></tr>';
	echo '<tr><th>Host / Port</th><td><input type="text" name="smtp_host" value="' . esc_attr( $s['smtp_host'] ) . '" class="regular-text"> : <input type="number" name="smtp_port" value="' . (int) $s['smtp_port'] . '" style="width:80px"></td></tr>';
	echo '<tr><th>Username</th><td><input type="text" name="smtp_user" value="' . esc_attr( $s['smtp_user'] ) . '" class="regular-text"></td></tr>';
	echo '<tr><th>App password</th><td><input type="password" name="smtp_pass" value="' . esc_attr( $s['smtp_pass'] ) . '" class="regular-text"></td></tr>';
	echo '<tr><th>From address</th><td><input type="email" name="smtp_from" value="' . esc_attr( $s['smtp_from'] ) . '" class="regular-text"></td></tr>';
	echo '<tr><th>From name</th><td><input type="text" name="smtp_from_name" value="' . esc_attr( $s['smtp_from_name'] ) . '" class="regular-text"></td></tr>';
	echo '</table>';

	echo '<p><button class="button button-primary" name="uf_leads_save" value="1">Save settings</button></p></form></div>';
}

/* -------------------------------------------------------------------------
 * 6. Front-end assets
 * ---------------------------------------------------------------------- */

add_action( 'wp_enqueue_scripts', function () {
	$s    = uf_leads_settings();
	$deps = array();
	if ( ! empty( $s['turnstile_site'] ) ) {
		wp_register_script( 'cf-turnstile', 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit', array(), null, true );
		$deps[] = 'cf-turnstile';
	}
	wp_register_script( 'uf-lead-form', plugins_url( 'lead-form.js', __FILE__ ), $deps, '1.2.0', true );
	wp_localize_script( 'uf-lead-form', 'UFLead', array(
		'endpoint'   => esc_url_raw( rest_url( 'uf/v1/lead' ) ),
		'turnstile'  => $s['turnstile_site'],
		'thanksText' => 'Thanks — that landed. I\'ll be in touch within 24 hours.',
	) );
	wp_enqueue_script( 'uf-lead-form' );
} );
