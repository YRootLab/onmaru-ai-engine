-- OnMaru public corpus snapshot schema and test seed (Issue #122)
CREATE SCHEMA IF NOT EXISTS ai;

CREATE TABLE IF NOT EXISTS ai.documents (
    document_id VARCHAR(64) PRIMARY KEY,
    source_id VARCHAR(64) NOT NULL,
    revision_id VARCHAR(64) NOT NULL,
    title VARCHAR(256) NOT NULL,
    body TEXT NOT NULL,
    region_code VARCHAR(32),
    category_code VARCHAR(32),
    eligibility_status VARCHAR(16) NOT NULL DEFAULT 'PUBLIC',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_documents_revision ON ai.documents (revision_id, eligibility_status);
CREATE INDEX IF NOT EXISTS idx_documents_region ON ai.documents (region_code);
CREATE INDEX IF NOT EXISTS idx_documents_category ON ai.documents (category_code);

CREATE TABLE IF NOT EXISTS ai.reviewed_facts (
    fact_id VARCHAR(64) PRIMARY KEY,
    place_id VARCHAR(64) NOT NULL,
    subject VARCHAR(128) NOT NULL,
    predicate VARCHAR(64) NOT NULL,
    object_value TEXT NOT NULL,
    confidence NUMERIC(3, 2) DEFAULT 1.0,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Seed minimal public catalog snapshot places
INSERT INTO ai.documents (document_id, source_id, revision_id, title, body, region_code, category_code, eligibility_status)
VALUES
    ('doc-p1', 'p-tourapi-126537', 'corpus-1', '경복궁', '조선 왕조의 법궁으로 서울 종로구에 위치한 대표 궁궐입니다.', 'kr-11', 'HISTORIC_SITE', 'PUBLIC'),
    ('doc-p2', 'p-tourapi-1245865', 'corpus-1', '북촌한옥마을', '조선시대 양반들의 거주지였던 전통 한옥 밀집 지역입니다.', 'kr-11', 'HISTORIC_SITE', 'PUBLIC'),
    ('doc-p3', 'p-tourapi-126508', 'corpus-1', '덕수궁', '대한제국의 황궁으로 전통 목조 건축과 서양식 석조전이 공존합니다.', 'kr-11', 'HISTORIC_SITE', 'PUBLIC'),
    ('doc-p4', 'p-tourapi-127438', 'corpus-1', '전주한옥마을', '전주 풍남동 일대에 위치한 대규모 전통 한옥 군락지입니다.', 'kr-45-jeonju', 'HISTORIC_SITE', 'PUBLIC')
ON CONFLICT (document_id) DO NOTHING;
