--liquibase formatted sql

--changeset mlf:001-user
CREATE TABLE iam_user (
    id UUID PRIMARY KEY,
    login VARCHAR(128) NOT NULL UNIQUE CHECK (login = lower(login) AND char_length(trim(login)) > 0),
    display_name VARCHAR(200) NOT NULL CHECK (char_length(trim(display_name)) > 0),
    password_hash VARCHAR(512),
    status VARCHAR(16) NOT NULL CHECK (status IN ('ACTIVE','DISABLED')),
    platform_admin BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    revision BIGINT NOT NULL DEFAULT 0 CHECK (revision >= 0)
);
--rollback DROP TABLE iam_user;

--changeset mlf:002-role
CREATE TABLE iam_role (
    code VARCHAR(32) PRIMARY KEY CHECK (code IN ('PROJECT_MANAGER','ANNOTATOR','REVIEWER','ML_ENGINEER'))
);
--rollback DROP TABLE iam_role;

--changeset mlf:003-project
CREATE TABLE project (
    id UUID PRIMARY KEY,
    code VARCHAR(128) NOT NULL UNIQUE CHECK (char_length(trim(code)) > 0),
    name VARCHAR(200) NOT NULL CHECK (char_length(trim(name)) > 0),
    status VARCHAR(16) NOT NULL CHECK (status IN ('ACTIVE','ARCHIVED')),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    revision BIGINT NOT NULL DEFAULT 0 CHECK (revision >= 0)
);
--rollback DROP TABLE project;

--changeset mlf:004-project-member
CREATE TABLE project_member (
    id UUID PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES project(id),
    user_id UUID NOT NULL REFERENCES iam_user(id),
    role_code VARCHAR(32) NOT NULL REFERENCES iam_role(code),
    status VARCHAR(16) NOT NULL CHECK (status IN ('ACTIVE','REVOKED')),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    revision BIGINT NOT NULL DEFAULT 0 CHECK (revision >= 0),
    CONSTRAINT uq_project_member_role UNIQUE (project_id,user_id,role_code)
);
--rollback DROP TABLE project_member;

--changeset mlf:005-taxonomy-version
CREATE TABLE taxonomy_version (
    id UUID PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES project(id),
    taxonomy_id VARCHAR(128) NOT NULL CHECK (taxonomy_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
    version_code VARCHAR(128) NOT NULL CHECK (version_code ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
    display_name VARCHAR(200) NOT NULL CHECK (char_length(trim(display_name)) > 0),
    status VARCHAR(16) NOT NULL CHECK (status IN ('DRAFT','PUBLISHED','RETIRED')),
    predecessor_id UUID,
    exact_utf8 BYTEA,
    sha256 VARCHAR(64) CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    published_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    revision BIGINT NOT NULL DEFAULT 0 CHECK (revision >= 0),
    CONSTRAINT uq_taxonomy_version UNIQUE (project_id,taxonomy_id,version_code),
    CONSTRAINT uq_taxonomy_project_id UNIQUE (project_id,id),
    CONSTRAINT uq_taxonomy_family_id UNIQUE (project_id,taxonomy_id,id),
    CONSTRAINT fk_taxonomy_predecessor FOREIGN KEY (project_id,taxonomy_id,predecessor_id)
        REFERENCES taxonomy_version(project_id,taxonomy_id,id),
    CONSTRAINT ck_taxonomy_not_own_predecessor CHECK (predecessor_id IS NULL OR predecessor_id <> id),
    CONSTRAINT ck_taxonomy_publication CHECK (
        (status = 'DRAFT' AND exact_utf8 IS NULL AND sha256 IS NULL AND published_at IS NULL)
        OR (status IN ('PUBLISHED','RETIRED') AND exact_utf8 IS NOT NULL
            AND octet_length(exact_utf8) BETWEEN 1 AND 1048576 AND sha256 IS NOT NULL AND published_at IS NOT NULL)
    )
);
--rollback DROP TABLE taxonomy_version;

--changeset mlf:006-taxonomy-category
CREATE TABLE taxonomy_category (
    id UUID PRIMARY KEY,
    taxonomy_version_id UUID NOT NULL REFERENCES taxonomy_version(id),
    stable_category_id VARCHAR(128) NOT NULL CHECK (stable_category_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
    category_code VARCHAR(9) NOT NULL,
    category_title VARCHAR(200) NOT NULL CHECK (char_length(trim(category_title)) > 0),
    parent_code VARCHAR(9),
    coco_id BIGINT,
    scope VARCHAR(16) NOT NULL CHECK (scope IN ('MATERIAL','INSTANCE','BOTH')),
    assignable BOOLEAN NOT NULL,
    active BOOLEAN NOT NULL,
    description VARCHAR(2000) NOT NULL,
    CONSTRAINT uq_taxonomy_category_code UNIQUE (taxonomy_version_id,category_code),
    CONSTRAINT uq_taxonomy_category_stable UNIQUE (taxonomy_version_id,stable_category_id),
    CONSTRAINT uq_taxonomy_coco UNIQUE (taxonomy_version_id,coco_id),
    CONSTRAINT fk_taxonomy_category_parent FOREIGN KEY (taxonomy_version_id,parent_code)
        REFERENCES taxonomy_category(taxonomy_version_id,category_code),
    CONSTRAINT ck_taxonomy_category_code CHECK (
        category_code ~ '^[0-9]{9}$' AND substring(category_code,1,3) <> '000'
        AND (substring(category_code,4,3) <> '000' OR substring(category_code,7,3) = '000')
    ),
    CONSTRAINT ck_taxonomy_category_parent CHECK (
        (substring(category_code,4,6) = '000000' AND parent_code IS NULL)
        OR (substring(category_code,4,3) <> '000' AND substring(category_code,7,3) = '000'
            AND parent_code IS NOT NULL AND parent_code = substring(category_code,1,3) || '000000')
        OR (substring(category_code,4,3) <> '000' AND substring(category_code,7,3) <> '000'
            AND parent_code IS NOT NULL AND parent_code = substring(category_code,1,6) || '000')
    ),
    CONSTRAINT ck_taxonomy_category_coco CHECK (
        CASE WHEN assignable AND scope IN ('INSTANCE','BOTH')
            THEN coco_id IS NOT NULL AND coco_id = CAST(category_code AS BIGINT)
            ELSE coco_id IS NULL END
    )
);
--rollback DROP TABLE taxonomy_category;

--changeset mlf:007-taxonomy-attribute
CREATE TABLE taxonomy_attribute (
    id UUID PRIMARY KEY,
    taxonomy_version_id UUID NOT NULL REFERENCES taxonomy_version(id),
    attribute_id VARCHAR(128) NOT NULL CHECK (attribute_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
    name VARCHAR(200) NOT NULL CHECK (char_length(trim(name)) > 0),
    scope VARCHAR(16) NOT NULL CHECK (scope IN ('MATERIAL','INSTANCE')),
    category_ids_json TEXT NOT NULL CHECK (char_length(trim(category_ids_json)) > 0),
    value_type VARCHAR(16) NOT NULL CHECK (value_type IN ('ENUM','BOOL','INT','DECIMAL','TEXT')),
    is_required BOOLEAN NOT NULL,
    constraints_json TEXT NOT NULL CHECK (char_length(trim(constraints_json)) > 0),
    augmentation_policy VARCHAR(16) NOT NULL DEFAULT 'REVIEW' CHECK (augmentation_policy IN ('REVIEW','INHERIT')),
    CONSTRAINT uq_taxonomy_attribute UNIQUE (taxonomy_version_id,attribute_id),
    CONSTRAINT ck_taxonomy_attribute_inherit CHECK (augmentation_policy <> 'INHERIT' OR scope = 'INSTANCE')
);
--rollback DROP TABLE taxonomy_attribute;

--changeset mlf:008-current-taxonomy
ALTER TABLE project ADD COLUMN current_taxonomy_version_id UUID;
ALTER TABLE project ADD CONSTRAINT fk_project_current_taxonomy FOREIGN KEY (id,current_taxonomy_version_id)
    REFERENCES taxonomy_version(project_id,id);
--rollback ALTER TABLE project DROP CONSTRAINT fk_project_current_taxonomy;
--rollback ALTER TABLE project DROP COLUMN current_taxonomy_version_id;

--changeset mlf:009-role-seed
INSERT INTO iam_role(code) VALUES ('PROJECT_MANAGER'),('ANNOTATOR'),('REVIEWER'),('ML_ENGINEER');
--rollback DELETE FROM iam_role WHERE code IN ('PROJECT_MANAGER','ANNOTATOR','REVIEWER','ML_ENGINEER');
