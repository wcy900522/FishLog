-- Scope matches the public list. Only public post metadata enters recommendations.
WITH origin AS (
    SELECT p.id, p.section, p.tag, p.created_at
    FROM posts p JOIN users u ON u.id = p.user_id
    WHERE p.id = :post_id AND NOT p.is_hidden
), matched_dimensions AS (
    SELECT b.owner_id AS id, t.dimension,
           MAX(CASE
                WHEN t.dimension = 'topic' THEN 35
                WHEN t.dimension = 'method' THEN 25
                WHEN t.dimension = 'channel' AND a.is_primary AND b.is_primary THEN 20
                WHEN t.dimension = 'channel' THEN 10
                WHEN t.dimension = 'target_species' THEN 15
                WHEN t.dimension IN ('scene','water_type','content_type') THEN 10
                ELSE 0 END) AS weight
    FROM origin o JOIN posts_classification a ON a.owner_id = o.id
    JOIN classification_terms source ON source.key = a.term_key
    JOIN classification_terms t ON t.key = COALESCE(source.redirect_key, source.key) AND t.active
    JOIN classification_terms candidate ON candidate.key = t.key OR candidate.redirect_key = t.key
    JOIN posts_classification b ON b.term_key = candidate.key AND b.owner_id <> o.id
    GROUP BY b.owner_id, t.dimension
), relevance AS (
    SELECT id, SUM(weight) AS score FROM matched_dimensions GROUP BY id
), candidates AS (
    SELECT p.id, p.created_at, p.section = o.section AS same_section,
           COALESCE(r.score, 0) + CASE WHEN EXISTS (
              SELECT 1 FROM post_classification_spots a
              JOIN post_classification_spots b ON b.spot_id = a.spot_id
              JOIN fishing_spots f ON f.id = a.spot_id
              WHERE a.post_id = o.id AND b.post_id = p.id AND f.publish_status = 'published'
                AND f.fishing_status NOT IN ('restricted', 'prohibited')
                AND COALESCE(f.catalog_data ->> 'sensitive', 'false') <> 'true'
                AND COALESCE(f.catalog_data ->> 'operating_status', '') <> 'closed'
                AND COALESCE(f.catalog_data ->> 'next_review_at', '9999-12-31') >= CAST(CURRENT_DATE AS TEXT)
           ) THEN 10 ELSE 0 END AS score,
           p.tag = o.tag AND p.tag NOT IN ('', '钓友交流') AND p.section = o.section AS same_tag,
           (p.created_at, p.id) < (o.created_at, o.id) AS older
    FROM origin o JOIN posts p ON p.id <> o.id
    JOIN users u ON u.id = p.user_id
    LEFT JOIN relevance r ON r.id = p.id
    WHERE NOT p.is_hidden AND (p.section = o.section OR r.score >= 25)
), adjacent_older AS (
    SELECT id FROM candidates WHERE (score > 0 OR same_tag) AND same_section AND older
    ORDER BY created_at DESC, id DESC LIMIT 1
), adjacent_newer AS (
    SELECT id FROM candidates WHERE (score > 0 OR same_tag) AND same_section AND NOT older
    ORDER BY created_at, id LIMIT 1
), related_pool AS (
    SELECT id, created_at, score FROM candidates WHERE score > 0 OR same_tag
    ORDER BY score DESC, created_at DESC NULLS LAST, id DESC LIMIT 60
), related AS (
    SELECT c.id, c.score,
          (SELECT COUNT(*) FROM comments WHERE post_id = c.id AND created_at >= :recent_since)
          + (SELECT COUNT(*) FROM post_likes WHERE post_id = c.id AND created_at >= :recent_since) AS activity
    FROM related_pool c
    ORDER BY c.score DESC, activity DESC, c.created_at DESC NULLS LAST, c.id DESC LIMIT 6
), latest AS (
    SELECT id FROM candidates
    WHERE same_section AND NOT EXISTS (SELECT 1 FROM related WHERE related.id = candidates.id)
    ORDER BY created_at DESC NULLS LAST, id DESC LIMIT 4
), selected AS (
    SELECT id, 'related' AS kind, score, activity FROM related
    UNION ALL SELECT id, 'latest', 0, 0 FROM latest
    UNION ALL SELECT id, 'previous', 0, 0 FROM adjacent_older
    UNION ALL SELECT id, 'next', 0, 0 FROM adjacent_newer
)
SELECT s.kind, p.id, p.title, p.tag, p.created_at, p.image_urls ->> 0 AS cover
FROM origin o LEFT JOIN selected s ON TRUE LEFT JOIN posts p ON p.id = s.id
ORDER BY s.score DESC, s.activity DESC, p.created_at DESC NULLS LAST, p.id DESC
