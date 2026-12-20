<?php
/**
 * Plugin Name: Rukn Egypt English permalinks
 * Description: Public English URLs are /en/{slug}/ instead of /en/{slug}-en/. Does not change post titles.
 * Version: 1.0.0
 */

if (!defined('ABSPATH')) {
    exit;
}

function rukn_eg_en_strip_slug($slug)
{
    return (is_string($slug) && substr($slug, -3) === '-en') ? substr($slug, 0, -3) : $slug;
}

function rukn_eg_request_is_english()
{
    $uri = isset($_SERVER['REQUEST_URI']) ? (string) $_SERVER['REQUEST_URI'] : '';
    return (strpos($uri, '/eg/en/') !== false) || (strpos($uri, '/en/') !== false);
}

add_filter('post_link', 'rukn_eg_en_permalink', 20, 2);
add_filter('post_type_link', 'rukn_eg_en_permalink', 20, 2);
function rukn_eg_en_permalink($permalink, $post)
{
    $post = get_post($post);
    if (!$post || $post->post_type !== 'post') {
        return $permalink;
    }
    $slug = $post->post_name;
    if (substr($slug, -3) !== '-en') {
        return $permalink;
    }
    if (strpos($permalink, '/en/') === false) {
        return $permalink;
    }
    $base = substr($slug, 0, -3);
    return str_replace($slug, $base, $permalink);
}

add_filter('rank_math/frontend/canonical', function ($canonical) {
    if (!is_string($canonical) || strpos($canonical, '/en/') === false) {
        return $canonical;
    }
    return preg_replace('#(/en/[^/]+)-en(/)?$#', '$1$2', $canonical);
}, 99);

add_filter('request', function ($qv) {
    if (empty($qv['name']) || !rukn_eg_request_is_english()) {
        return $qv;
    }
    $name = $qv['name'];
    if (substr($name, -3) === '-en') {
        return $qv;
    }
    $en = get_page_by_path($name . '-en', OBJECT, 'post');
    if ($en) {
        $qv['name'] = $name . '-en';
    }
    return $qv;
}, 1);

add_action('template_redirect', function () {
    if (!rukn_eg_request_is_english() || !is_singular('post')) {
        return;
    }
    $post = get_queried_object();
    if (!$post || empty($post->post_name) || substr($post->post_name, -3) !== '-en') {
        return;
    }
    $uri = isset($_SERVER['REQUEST_URI']) ? (string) $_SERVER['REQUEST_URI'] : '';
    if (!preg_match('#/en/([^/]+)-en/?#', $uri)) {
        return;
    }
    $target = home_url('/en/' . substr($post->post_name, 0, -3) . '/');
    wp_safe_redirect($target, 301);
    exit;
}, 1);
