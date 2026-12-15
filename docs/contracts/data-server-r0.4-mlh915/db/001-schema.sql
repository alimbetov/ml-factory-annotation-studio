-- mlH915 fresh-install design candidate only; not an ALTER migration or deployed schema.
-- Active H9 only; reserved storage width does not admit extended profiles.
--liquibase formatted sql
--changeset mlf-design:001-schema-r0.2 splitStatements:false
-- DESIGN CANDIDATE, NOT EXECUTED OR APPROVED. Forward-only baseline; restore backup for rollback.
-- PostgreSQL 15+ candidate; exact supported runtime version to freeze.
CREATE SCHEMA mlf;
CREATE DOMAIN mlf.sha256 AS text CHECK (VALUE ~ '^[0-9a-f]{64}$');
CREATE DOMAIN mlf.revision AS bigint CHECK (VALUE BETWEEN 1 AND 9007199254740991);

CREATE TABLE mlf.iam_tenant (
  id uuid NOT NULL,
  code text NOT NULL CHECK (length(code) BETWEEN 1 AND 128),
  name text NOT NULL,
  status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'BLOCKED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (id),
  UNIQUE (code)
);

CREATE TABLE mlf.iam_user (
  id uuid NOT NULL,
  login_norm text NOT NULL CHECK (length(login_norm) BETWEEN 1 AND 254),
  display_name text NOT NULL,
  password_hash text NOT NULL CHECK (length(password_hash) BETWEEN 20 AND 255),
  status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'BLOCKED')),
  credential_version mlf.revision NOT NULL DEFAULT 1,
  must_change boolean NOT NULL DEFAULT true,
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (id),
  UNIQUE (login_norm)
);

CREATE TABLE mlf.iam_role (
  code text NOT NULL,
  scope text NOT NULL CHECK (scope IN ('PLATFORM', 'TENANT', 'PROJECT')),
  PRIMARY KEY (code),
  UNIQUE (code, scope)
);

CREATE TABLE mlf.iam_permission (
  code text NOT NULL,
  predicate text NOT NULL,
  PRIMARY KEY (code)
);

CREATE TABLE mlf.iam_role_permission (
  role_code text NOT NULL,
  permission_code text NOT NULL,
  PRIMARY KEY (role_code, permission_code),
  FOREIGN KEY (role_code) REFERENCES mlf.iam_role (code) ON DELETE RESTRICT,
  FOREIGN KEY (permission_code) REFERENCES mlf.iam_permission (code) ON DELETE RESTRICT
);

CREATE TABLE mlf.iam_tenant_member (
  tenant_id uuid NOT NULL,
  user_id uuid NOT NULL,
  id uuid NOT NULL,
  status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'REVOKED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, id),
  UNIQUE (tenant_id, user_id),
  FOREIGN KEY (tenant_id) REFERENCES mlf.iam_tenant (id) ON DELETE RESTRICT,
  FOREIGN KEY (user_id) REFERENCES mlf.iam_user (id) ON DELETE RESTRICT
);

CREATE TABLE mlf.iam_tenant_member_role (
  tenant_id uuid NOT NULL,
  member_id uuid NOT NULL,
  role_code text NOT NULL,
  role_scope text NOT NULL DEFAULT 'TENANT' CHECK (role_scope='TENANT'),
  PRIMARY KEY (tenant_id, member_id, role_code),
  FOREIGN KEY (tenant_id, member_id) REFERENCES mlf.iam_tenant_member (tenant_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (role_code, role_scope) REFERENCES mlf.iam_role (code, scope) ON DELETE RESTRICT
);

CREATE TABLE mlf.iam_platform_admin (
  user_id uuid NOT NULL,
  service_tenant_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (user_id),
  FOREIGN KEY (service_tenant_id, user_id) REFERENCES mlf.iam_tenant_member (tenant_id, user_id) ON DELETE RESTRICT
);

CREATE TABLE mlf.iam_session (
  tenant_id uuid NOT NULL,
  id uuid NOT NULL,
  user_id uuid NOT NULL,
  token_sha256 mlf.sha256 NOT NULL,
  client_type text NOT NULL CHECK (client_type IN ('DESKTOP', 'WEB')),
  credential_version mlf.revision NOT NULL,
  issued_at timestamptz NOT NULL,
  last_seen_at timestamptz NOT NULL,
  idle_expires_at timestamptz NOT NULL,
  absolute_expires_at timestamptz NOT NULL,
  revoked_at timestamptz,
  PRIMARY KEY (tenant_id, id),
  UNIQUE (token_sha256),
  UNIQUE (tenant_id, id, user_id),
  FOREIGN KEY (tenant_id, user_id) REFERENCES mlf.iam_tenant_member (tenant_id, user_id) ON DELETE RESTRICT,
  CHECK (issued_at <= last_seen_at AND last_seen_at <= idle_expires_at AND idle_expires_at <= absolute_expires_at),
  CHECK (revoked_at IS NULL OR revoked_at >= issued_at)
);

CREATE TABLE mlf.iam_login_attempt (
  id uuid NOT NULL,
  login_fingerprint mlf.sha256 NOT NULL,
  ip_fingerprint mlf.sha256 NOT NULL,
  outcome text NOT NULL CHECK (outcome IN ('SUCCESS', 'DENIED', 'RATE_LIMITED')),
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (id)
);

CREATE TABLE mlf.project (
  tenant_id uuid NOT NULL,
  id uuid NOT NULL,
  code text NOT NULL,
  name text NOT NULL,
  status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'ARCHIVED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, id),
  UNIQUE (tenant_id, code),
  FOREIGN KEY (tenant_id) REFERENCES mlf.iam_tenant (id) ON DELETE RESTRICT
);

CREATE TABLE mlf.iam_project_member (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  user_id uuid NOT NULL,
  status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'REVOKED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, user_id),
  FOREIGN KEY (tenant_id, user_id) REFERENCES mlf.iam_tenant_member (tenant_id, user_id) ON DELETE RESTRICT
);

CREATE TABLE mlf.iam_project_member_role (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  member_id uuid NOT NULL,
  role_code text NOT NULL,
  role_scope text NOT NULL DEFAULT 'PROJECT' CHECK (role_scope='PROJECT'),
  PRIMARY KEY (tenant_id, project_id, member_id, role_code),
  FOREIGN KEY (tenant_id, project_id, member_id) REFERENCES mlf.iam_project_member (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (role_code, role_scope) REFERENCES mlf.iam_role (code, scope) ON DELETE RESTRICT
);

CREATE TABLE mlf.stored_object (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  zone text NOT NULL CHECK (zone IN ('RAW', 'FRAMES', 'CANONICAL', 'STAGING', 'ANNOTATIONS', 'AUGMENTED', 'DATASETS', 'REPORTS')),
  storage_key text NOT NULL CHECK (length(storage_key) BETWEEN 1 AND 1024),
  object_version text NOT NULL CHECK (length(object_version)>0),
  sha256 mlf.sha256 NOT NULL,
  size_bytes bigint NOT NULL CHECK (size_bytes>0),
  media_type text NOT NULL,
  status text NOT NULL DEFAULT 'STAGED' CHECK (status IN ('STAGED', 'PROTECTED', 'QUARANTINED', 'DELETED')),
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (storage_key, object_version)
);

CREATE TABLE mlf.taxonomy_version (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  taxonomy_id text NOT NULL CHECK (taxonomy_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
  version_code text NOT NULL CHECK (version_code ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}
  predecessor_id uuid,
  display_name text NOT NULL CHECK (length(btrim(display_name)) BETWEEN 1 AND 200),
  sha256 mlf.sha256 NOT NULL,
  exact_utf8 bytea NOT NULL CHECK (octet_length(exact_utf8) BETWEEN 1 AND 1048576),
  status text NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'PUBLISHED', 'RETIRED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, taxonomy_id, version_code),
  UNIQUE (tenant_id, project_id, version_code),
  UNIQUE (tenant_id, project_id, id, taxonomy_id),
  FOREIGN KEY (tenant_id, project_id, predecessor_id, taxonomy_id) REFERENCES mlf.taxonomy_version (tenant_id, project_id, id, taxonomy_id) ON DELETE RESTRICT
);

CREATE TABLE mlf.taxonomy_category (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  taxonomy_version_id uuid NOT NULL,
  stable_category_id text NOT NULL CHECK (stable_category_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
  coco_id bigint CHECK (coco_id BETWEEN 1 AND 999999999),
  code varchar(15) NOT NULL CHECK (code ~ '^[0-9]{9}$' AND length(code)=9),
  name text NOT NULL CHECK (length(name)<=200 AND length(btrim(name))>=1),
  scope text NOT NULL CHECK (scope IN ('INSTANCE','MATERIAL','BOTH')),
  assignable boolean NOT NULL,
  active boolean NOT NULL,
  description text NOT NULL CHECK (length(description)<=2000),
  parent_stable_id text,
  CHECK (substring(code from 1 for 3)<>'000'),
  CHECK (substring(code from 4 for 3)<>'000' OR right(code,3)='000'),
  CHECK ((parent_stable_id IS NULL) = (right(code,6)='000')),
  CHECK (assignable OR coco_id IS NULL),
  CHECK (NOT assignable OR scope='MATERIAL' OR coco_id IS NOT NULL),
  CHECK (CASE WHEN assignable AND scope IN ('INSTANCE','BOTH') THEN coco_id IS NOT NULL AND coco_id=code::bigint ELSE coco_id IS NULL END),
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, taxonomy_version_id, stable_category_id),
  UNIQUE (tenant_id, project_id, taxonomy_version_id, coco_id),
  UNIQUE (tenant_id, project_id, taxonomy_version_id, code),
  FOREIGN KEY (tenant_id, project_id, taxonomy_version_id) REFERENCES mlf.taxonomy_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, taxonomy_version_id, parent_stable_id) REFERENCES mlf.taxonomy_category (tenant_id, project_id, taxonomy_version_id, stable_category_id) ON DELETE RESTRICT
);

CREATE TABLE mlf.taxonomy_attribute (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  taxonomy_version_id uuid NOT NULL,
  attribute_id text NOT NULL CHECK (attribute_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 200),
  scope text NOT NULL CHECK (scope IN ('MATERIAL','INSTANCE')),
  category_ids jsonb NOT NULL CHECK (jsonb_typeof(category_ids)='array' AND jsonb_array_length(category_ids) BETWEEN 1 AND 2000),
  value_type text NOT NULL CHECK (value_type IN ('ENUM','BOOL','INT','DECIMAL','TEXT')),
  required boolean NOT NULL,
  constraints_json jsonb NOT NULL CHECK (jsonb_typeof(constraints_json)='object'),
  augmentation_policy text NOT NULL DEFAULT 'REVIEW' CHECK (augmentation_policy IN ('REVIEW','INHERIT')),
  CHECK (augmentation_policy<>'INHERIT' OR scope='INSTANCE'),
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, taxonomy_version_id, attribute_id),
  FOREIGN KEY (tenant_id, project_id, taxonomy_version_id) REFERENCES mlf.taxonomy_version (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.profile_version (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  profile_id uuid NOT NULL,
  version_code text NOT NULL,
  profile_type text NOT NULL CHECK (profile_type IN ('PREPARATION', 'VIDEO', 'SARA', 'QC', 'GROUP', 'SPLIT', 'OFFLINE')),
  predecessor_id uuid,
  sha256 mlf.sha256 NOT NULL,
  exact_utf8 bytea NOT NULL CHECK (octet_length(exact_utf8) BETWEEN 1 AND 4194304),
  status text NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'PUBLISHED', 'RETIRED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, profile_id, version_code),
  UNIQUE (tenant_id, project_id, id, profile_type),
  FOREIGN KEY (tenant_id, project_id, predecessor_id) REFERENCES mlf.profile_version (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.project_context_version (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  context_code text NOT NULL,
  taxonomy_version_id uuid NOT NULL,
  raw_policy text NOT NULL CHECK (raw_policy IN ('REQUIRED', 'OPTIONAL', 'DERIVED_ONLY')),
  offline_max_seconds integer NOT NULL CHECK(offline_max_seconds BETWEEN 0 AND 604800),
  sha256 mlf.sha256 NOT NULL,
  policy_json jsonb NOT NULL CHECK(jsonb_typeof(policy_json)='object'),
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, context_code),
  FOREIGN KEY (tenant_id, project_id, taxonomy_version_id) REFERENCES mlf.taxonomy_version (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.project_context_profile (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  context_id uuid NOT NULL,
  profile_version_id uuid NOT NULL,
  profile_type text NOT NULL,
  PRIMARY KEY (tenant_id, project_id, context_id, profile_type),
  FOREIGN KEY (tenant_id, project_id, context_id) REFERENCES mlf.project_context_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, profile_version_id, profile_type) REFERENCES mlf.profile_version (tenant_id, project_id, id, profile_type) ON DELETE RESTRICT
);

CREATE TABLE mlf.project_current_context (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  context_id uuid NOT NULL,
  PRIMARY KEY (tenant_id, project_id),
  FOREIGN KEY (tenant_id, project_id, context_id) REFERENCES mlf.project_context_version (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.observation_group (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  identity_policy text NOT NULL,
  status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'QUARANTINED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.group_assignment (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  group_id uuid NOT NULL,
  policy_version_id uuid NOT NULL,
  split text NOT NULL CHECK (split IN ('UNASSIGNED', 'TRAIN', 'VAL', 'TEST')),
  assignment_revision mlf.revision NOT NULL,
  active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, group_id, assignment_revision),
  UNIQUE (tenant_id, project_id, id, group_id, split),
  FOREIGN KEY (tenant_id, project_id, group_id) REFERENCES mlf.observation_group (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, policy_version_id) REFERENCES mlf.profile_version (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.source_asset (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  origin text NOT NULL CHECK (origin IN ('SERVER_IMAGE', 'SERVER_VIDEO', 'LOCAL_IMAGE', 'LOCAL_VIDEO')),
  display_name text NOT NULL,
  rights_ref text NOT NULL,
  group_id uuid NOT NULL,
  status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'QUARANTINED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, group_id) REFERENCES mlf.observation_group (tenant_id, project_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, id, group_id)
);

CREATE TABLE mlf.source_version (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  source_id uuid NOT NULL,
  version_no mlf.revision NOT NULL,
  sha256 mlf.sha256 NOT NULL,
  size_bytes bigint NOT NULL CHECK(size_bytes>0),
  media_type text NOT NULL,
  verification text NOT NULL CHECK (verification IN ('VERIFIED_BYTES', 'CLIENT_DECLARED_REFERENCE')),
  object_id uuid,
  status text NOT NULL DEFAULT 'REGISTERED' CHECK (status IN ('REGISTERED', 'QUARANTINED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, source_id, version_no),
  UNIQUE (tenant_id, project_id, id, source_id),
  FOREIGN KEY (tenant_id, project_id, source_id) REFERENCES mlf.source_asset (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, object_id) REFERENCES mlf.stored_object (tenant_id, project_id, id) ON DELETE RESTRICT,
  CHECK ((verification='VERIFIED_BYTES' AND object_id IS NOT NULL) OR (verification='CLIENT_DECLARED_REFERENCE' AND object_id IS NULL))
);

CREATE TABLE mlf.task (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  context_id uuid NOT NULL,
  kind text NOT NULL CHECK (kind IN ('ANNOTATION', 'INTAKE', 'SARA', 'SOURCE_IMPORT')),
  status text NOT NULL DEFAULT 'CREATED' CHECK (status IN ('CREATED', 'ASSIGNED', 'CLAIMED', 'SUBMITTED', 'COMPLETED', 'CHANGES_REQUESTED', 'CANCELLED')),
  assignee_id uuid,
  assignment_revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, context_id) REFERENCES mlf.project_context_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, assignee_id) REFERENCES mlf.iam_tenant_member (tenant_id, user_id) ON DELETE RESTRICT
);

CREATE TABLE mlf.task_source (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  task_id uuid NOT NULL,
  source_version_id uuid NOT NULL,
  PRIMARY KEY (tenant_id, project_id, task_id, source_version_id),
  UNIQUE (tenant_id, project_id, task_id),
  FOREIGN KEY (tenant_id, project_id, task_id) REFERENCES mlf.task (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, source_version_id) REFERENCES mlf.source_version (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.task_lease (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  task_id uuid NOT NULL,
  owner_id uuid NOT NULL,
  lease_revision mlf.revision NOT NULL DEFAULT 1,
  expires_at timestamptz NOT NULL,
  status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'RELEASED', 'EXPIRED', 'REVOKED', 'CONSUMED')),
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, task_id, id),
  UNIQUE (tenant_id, project_id, id, task_id, owner_id),
  FOREIGN KEY (tenant_id, project_id, task_id) REFERENCES mlf.task (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, owner_id) REFERENCES mlf.iam_tenant_member (tenant_id, user_id) ON DELETE RESTRICT,
  CHECK(expires_at>created_at)
);

CREATE TABLE mlf.source_registration (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  task_id uuid NOT NULL,
  lease_id uuid NOT NULL,
  actor_id uuid NOT NULL,
  assignment_revision mlf.revision NOT NULL,
  client_source_id text NOT NULL,
  origin text NOT NULL CHECK (origin IN ('SERVER_IMAGE','SERVER_VIDEO','LOCAL_IMAGE','LOCAL_VIDEO')),
  display_name text NOT NULL,
  media_type text NOT NULL,
  rights_ref text NOT NULL,
  receipt_id uuid,
  registered_at timestamptz,
  registered_assignment_revision mlf.revision,
  allocated_source_id uuid NOT NULL,
  allocated_version mlf.revision NOT NULL,
  raw_disposition text NOT NULL CHECK (raw_disposition IN ('UPLOADED', 'REFERENCE_ONLY')),
  sha256 mlf.sha256 NOT NULL,
  size_bytes bigint NOT NULL CHECK(size_bytes>0),
  status text NOT NULL DEFAULT 'STAGED' CHECK (status IN ('STAGED', 'VERIFYING', 'REGISTERED', 'REJECTED', 'CONFLICT', 'EXPIRED')),
  operation_id mlf.sha256 NOT NULL,
  registered_source_version_id uuid,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, actor_id, operation_id),
  UNIQUE (tenant_id, project_id, allocated_source_id, allocated_version),
  FOREIGN KEY (tenant_id, project_id, lease_id, task_id, actor_id) REFERENCES mlf.task_lease (tenant_id, project_id, id, task_id, owner_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, registered_source_version_id) REFERENCES mlf.source_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, receipt_id),
  CHECK ((status='REGISTERED' AND num_nonnulls(registered_source_version_id,receipt_id,registered_at,registered_assignment_revision)=4) OR (status<>'REGISTERED' AND num_nonnulls(registered_source_version_id,receipt_id,registered_at,registered_assignment_revision)=0)),
  CHECK (origin NOT IN ('SERVER_IMAGE','SERVER_VIDEO') OR raw_disposition='UPLOADED')
);

CREATE TABLE mlf.video_frame (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  source_version_id uuid NOT NULL,
  stream_index integer NOT NULL CHECK(stream_index>=0),
  decoded_index bigint NOT NULL CHECK(decoded_index>=0),
  source_pts bigint,
  source_stream_start_pts bigint,
  relative_timestamp_us bigint,
  time_base_numerator integer NOT NULL CHECK(time_base_numerator>0),
  time_base_denominator integer NOT NULL CHECK(time_base_denominator>0),
  timestamp_status text NOT NULL CHECK (timestamp_status IN ('VERIFIED', 'UNVERIFIED')),
  sha256 mlf.sha256 NOT NULL,
  extraction_profile_id uuid NOT NULL,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, source_version_id, stream_index, decoded_index),
  UNIQUE (tenant_id, project_id, id, source_version_id),
  FOREIGN KEY (tenant_id, project_id, source_version_id) REFERENCES mlf.source_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, extraction_profile_id) REFERENCES mlf.profile_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  CHECK (timestamp_status <> 'VERIFIED' OR (source_pts IS NOT NULL AND source_stream_start_pts IS NOT NULL AND relative_timestamp_us IS NOT NULL)),
  CHECK (timestamp_status <> 'UNVERIFIED' OR relative_timestamp_us IS NULL)
);

CREATE TABLE mlf.preparation_run (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  source_version_id uuid NOT NULL,
  frame_id uuid,
  profile_version_id uuid NOT NULL,
  recipe_json jsonb NOT NULL CHECK(jsonb_typeof(recipe_json)='object'),
  sha256 mlf.sha256 NOT NULL,
  engine_version text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, id, source_version_id),
  FOREIGN KEY (tenant_id, project_id, source_version_id) REFERENCES mlf.source_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, frame_id, source_version_id) REFERENCES mlf.video_frame (tenant_id, project_id, id, source_version_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, profile_version_id) REFERENCES mlf.profile_version (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.canonical_image (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  source_id uuid NOT NULL,
  group_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, id, source_id),
  FOREIGN KEY (tenant_id, project_id, source_id, group_id) REFERENCES mlf.source_asset (tenant_id, project_id, id, group_id) ON DELETE RESTRICT
);

CREATE TABLE mlf.canonical_version (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  image_id uuid NOT NULL,
  source_id uuid NOT NULL,
  source_version_id uuid NOT NULL,
  version_no mlf.revision NOT NULL,
  sha256 mlf.sha256 NOT NULL,
  width integer NOT NULL CHECK(width BETWEEN 1 AND 65535),
  height integer NOT NULL CHECK(height BETWEEN 1 AND 65535),
  object_id uuid NOT NULL,
  preparation_run_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, image_id, version_no),
  UNIQUE (tenant_id, project_id, id, image_id),
  FOREIGN KEY (tenant_id, project_id, image_id, source_id) REFERENCES mlf.canonical_image (tenant_id, project_id, id, source_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, source_version_id, source_id) REFERENCES mlf.source_version (tenant_id, project_id, id, source_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, preparation_run_id, source_version_id) REFERENCES mlf.preparation_run (tenant_id, project_id, id, source_version_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, object_id) REFERENCES mlf.stored_object (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.annotation (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  image_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, id, image_id),
  FOREIGN KEY (tenant_id, project_id, image_id) REFERENCES mlf.canonical_image (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.canonical_reservation (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  task_id uuid NOT NULL,
  lease_id uuid NOT NULL,
  actor_id uuid NOT NULL,
  assignment_revision mlf.revision NOT NULL,
  context_id uuid NOT NULL,
  source_version_id uuid NOT NULL,
  client_correlation_id text NOT NULL,
  allocated_image_id uuid NOT NULL,
  allocated_image_version mlf.revision NOT NULL,
  allocated_annotation_id uuid NOT NULL,
  allocated_annotation_revision mlf.revision NOT NULL,
  intent_sha256 mlf.sha256 NOT NULL,
  canonical_sha256 mlf.sha256 NOT NULL,
  width integer NOT NULL CHECK(width BETWEEN 1 AND 65535),
  height integer NOT NULL CHECK(height BETWEEN 1 AND 65535),
  expires_at timestamptz NOT NULL,
  status text NOT NULL DEFAULT 'RESERVED' CHECK (status IN ('RESERVED', 'CONSUMED', 'EXPIRED', 'CANCELLED')),
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, actor_id, client_correlation_id),
  UNIQUE (tenant_id, project_id, allocated_annotation_id, allocated_annotation_revision),
  UNIQUE (tenant_id, project_id, id, task_id, lease_id, actor_id),
  FOREIGN KEY (tenant_id, project_id, lease_id, task_id, actor_id) REFERENCES mlf.task_lease (tenant_id, project_id, id, task_id, owner_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, context_id) REFERENCES mlf.project_context_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, source_version_id) REFERENCES mlf.source_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  CHECK(expires_at>created_at)
);

CREATE TABLE mlf.annotation_revision (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  annotation_id uuid NOT NULL,
  image_id uuid NOT NULL,
  canonical_version_id uuid NOT NULL,
  taxonomy_version_id uuid NOT NULL,
  revision_no mlf.revision NOT NULL,
  manifest_sha256 mlf.sha256 NOT NULL,
  author_id uuid NOT NULL,
  annotation_object_id uuid NOT NULL,
  material_category_ids jsonb NOT NULL CHECK(jsonb_typeof(material_category_ids)='array'),
  material_attributes jsonb NOT NULL CHECK(jsonb_typeof(material_attributes)='object'),
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, annotation_id, revision_no),
  UNIQUE (tenant_id, project_id, id, taxonomy_version_id),
  UNIQUE (tenant_id, project_id, id, author_id),
  UNIQUE (tenant_id, project_id, id, canonical_version_id),
  FOREIGN KEY (tenant_id, project_id, annotation_id, image_id) REFERENCES mlf.annotation (tenant_id, project_id, id, image_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, canonical_version_id, image_id) REFERENCES mlf.canonical_version (tenant_id, project_id, id, image_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, taxonomy_version_id) REFERENCES mlf.taxonomy_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, annotation_object_id) REFERENCES mlf.stored_object (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, author_id) REFERENCES mlf.iam_tenant_member (tenant_id, user_id) ON DELETE RESTRICT
);

CREATE TABLE mlf.annotation_instance (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  annotation_revision_id uuid NOT NULL,
  taxonomy_version_id uuid NOT NULL,
  stable_instance_id uuid NOT NULL,
  category_id text NOT NULL CHECK (category_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
  geometry_type text NOT NULL CHECK (geometry_type IN ('POLYGON', 'MASK_RLE', 'BBOX')),
  geometry_json jsonb NOT NULL CHECK(jsonb_typeof(geometry_json)='object'),
  attributes_json jsonb NOT NULL CHECK(jsonb_typeof(attributes_json)='object'),
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, annotation_revision_id, stable_instance_id),
  FOREIGN KEY (tenant_id, project_id, annotation_revision_id, taxonomy_version_id) REFERENCES mlf.annotation_revision (tenant_id, project_id, id, taxonomy_version_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, taxonomy_version_id, category_id) REFERENCES mlf.taxonomy_category (tenant_id, project_id, taxonomy_version_id, stable_category_id) ON DELETE RESTRICT
);

CREATE TABLE mlf.submission (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  reservation_id uuid NOT NULL,
  task_id uuid NOT NULL,
  lease_id uuid NOT NULL,
  actor_id uuid NOT NULL,
  operation_id mlf.sha256 NOT NULL,
  manifest_sha256 mlf.sha256 NOT NULL,
  package_kind text NOT NULL CHECK (package_kind IN ('BASE', 'SARA')),
  status text NOT NULL DEFAULT 'STAGED' CHECK (status IN ('STAGED', 'VERIFYING', 'ACCEPTED', 'REJECTED', 'CONFLICT', 'EXPIRED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, actor_id, operation_id),
  UNIQUE (tenant_id, project_id, reservation_id),
  UNIQUE (tenant_id, project_id, id, actor_id),
  FOREIGN KEY (tenant_id, project_id, reservation_id, task_id, lease_id, actor_id) REFERENCES mlf.canonical_reservation (tenant_id, project_id, id, task_id, lease_id, actor_id) ON DELETE RESTRICT
);

CREATE TABLE mlf.upload_session (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  actor_id uuid NOT NULL,
  operation_id mlf.sha256 NOT NULL,
  source_registration_id uuid,
  submission_id uuid,
  expected_digest mlf.sha256 NOT NULL,
  status text NOT NULL DEFAULT 'STAGED' CHECK (status IN ('STAGED', 'UPLOADING', 'VERIFYING', 'VERIFIED', 'REJECTED', 'EXPIRED')),
  expires_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, actor_id, operation_id),
  UNIQUE (tenant_id, project_id, source_registration_id),
  UNIQUE (tenant_id, project_id, submission_id),
  FOREIGN KEY (tenant_id, actor_id) REFERENCES mlf.iam_tenant_member (tenant_id, user_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, source_registration_id) REFERENCES mlf.source_registration (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, submission_id) REFERENCES mlf.submission (tenant_id, project_id, id) ON DELETE RESTRICT,
  CHECK (num_nonnulls(source_registration_id,submission_id)=1),
  CHECK(expires_at>created_at)
);

CREATE TABLE mlf.upload_file (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  upload_id uuid NOT NULL,
  relative_path text NOT NULL CHECK(length(relative_path) BETWEEN 1 AND 200),
  sha256 mlf.sha256 NOT NULL,
  size_bytes bigint NOT NULL CHECK(size_bytes>0),
  media_type text NOT NULL,
  staged_object_id uuid,
  verified boolean NOT NULL DEFAULT false,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, upload_id, relative_path),
  FOREIGN KEY (tenant_id, project_id, upload_id) REFERENCES mlf.upload_session (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, staged_object_id) REFERENCES mlf.stored_object (tenant_id, project_id, id) ON DELETE RESTRICT,
  CHECK(NOT verified OR staged_object_id IS NOT NULL)
);

CREATE TABLE mlf.upload_part (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  upload_file_id uuid NOT NULL,
  part_no integer NOT NULL CHECK(part_no BETWEEN 1 AND 10000),
  sha256 mlf.sha256 NOT NULL,
  size_bytes bigint NOT NULL CHECK(size_bytes>0),
  storage_etag text,
  verified boolean NOT NULL DEFAULT false,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, upload_file_id, part_no),
  FOREIGN KEY (tenant_id, project_id, upload_file_id) REFERENCES mlf.upload_file (tenant_id, project_id, id) ON DELETE RESTRICT,
  CHECK(NOT verified OR storage_etag IS NOT NULL)
);

CREATE TABLE mlf.submission_receipt (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  submission_id uuid NOT NULL,
  annotation_revision_id uuid NOT NULL,
  author_id uuid NOT NULL,
  manifest_sha256 mlf.sha256 NOT NULL,
  verified_descriptor_sha256 mlf.sha256 NOT NULL,
  accepted_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, submission_id),
  UNIQUE (tenant_id, project_id, annotation_revision_id),
  UNIQUE (tenant_id, project_id, id, annotation_revision_id, author_id),
  FOREIGN KEY (tenant_id, project_id, submission_id, author_id) REFERENCES mlf.submission (tenant_id, project_id, id, actor_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, annotation_revision_id, author_id) REFERENCES mlf.annotation_revision (tenant_id, project_id, id, author_id) ON DELETE RESTRICT
);

CREATE TABLE mlf.validation_report (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  subject_type text NOT NULL CHECK (subject_type IN ('SUBMISSION', 'DATASET', 'SOURCE', 'SARA')),
  subject_id uuid NOT NULL,
  input_sha256 mlf.sha256 NOT NULL,
  validator_version text NOT NULL,
  validator_digest mlf.sha256 NOT NULL,
  status text NOT NULL CHECK (status IN ('PASS', 'REJECT', 'ERROR')),
  report_object_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, report_object_id) REFERENCES mlf.stored_object (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.review_decision (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  receipt_id uuid NOT NULL,
  annotation_revision_id uuid NOT NULL,
  author_id uuid NOT NULL,
  reviewer_id uuid NOT NULL,
  review_version mlf.revision NOT NULL,
  decision text NOT NULL CHECK (decision IN ('APPROVED', 'CHANGES_REQUESTED', 'REJECTED', 'REVOKED')),
  reason text,
  decided_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, receipt_id, review_version),
  UNIQUE (tenant_id, project_id, id, annotation_revision_id, decision),
  FOREIGN KEY (tenant_id, project_id, receipt_id, annotation_revision_id, author_id) REFERENCES mlf.submission_receipt (tenant_id, project_id, id, annotation_revision_id, author_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, reviewer_id) REFERENCES mlf.iam_tenant_member (tenant_id, user_id) ON DELETE RESTRICT,
  CHECK(reviewer_id<>author_id),
  CHECK(decision='APPROVED' OR (reason IS NOT NULL AND length(btrim(reason))>0))
);

CREATE TABLE mlf.augmentation_run (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  base_annotation_revision_id uuid NOT NULL,
  base_approval_id uuid NOT NULL,
  approval_decision text NOT NULL DEFAULT 'APPROVED' CHECK(approval_decision='APPROVED'),
  source_version_id uuid NOT NULL,
  group_id uuid NOT NULL,
  group_assignment_id uuid NOT NULL,
  split text NOT NULL DEFAULT 'TRAIN' CHECK(split='TRAIN'),
  recipe_sha256 mlf.sha256 NOT NULL,
  coverage_sha256 mlf.sha256 NOT NULL,
  derived_canonical_version_id uuid NOT NULL,
  width integer NOT NULL CHECK(width>0),
  height integer NOT NULL CHECK(height>0),
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, base_annotation_revision_id, recipe_sha256, derived_canonical_version_id),
  UNIQUE (tenant_id, project_id, derived_canonical_version_id),
  FOREIGN KEY (tenant_id, project_id, base_approval_id, base_annotation_revision_id, approval_decision) REFERENCES mlf.review_decision (tenant_id, project_id, id, annotation_revision_id, decision) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, source_version_id) REFERENCES mlf.source_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, group_assignment_id, group_id, split) REFERENCES mlf.group_assignment (tenant_id, project_id, id, group_id, split) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, derived_canonical_version_id) REFERENCES mlf.canonical_version (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.dataset (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  name text NOT NULL,
  status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'ARCHIVED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.dataset_version (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  dataset_id uuid NOT NULL,
  version_code text NOT NULL,
  policy_version_id uuid NOT NULL,
  manifest_sha256 mlf.sha256,
  manifest_object_id uuid,
  status text NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'BUILDING', 'VALIDATING', 'READY', 'REJECTED', 'QUARANTINED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, dataset_id, version_code),
  FOREIGN KEY (tenant_id, project_id, dataset_id) REFERENCES mlf.dataset (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, policy_version_id) REFERENCES mlf.profile_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, manifest_object_id) REFERENCES mlf.stored_object (tenant_id, project_id, id) ON DELETE RESTRICT,
  CHECK((manifest_sha256 IS NULL)=(manifest_object_id IS NULL)),
  CHECK(status NOT IN ('READY','QUARANTINED') OR manifest_sha256 IS NOT NULL)
);

CREATE TABLE mlf.dataset_item (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  dataset_version_id uuid NOT NULL,
  canonical_version_id uuid NOT NULL,
  annotation_revision_id uuid NOT NULL,
  approval_id uuid NOT NULL,
  approval_decision text NOT NULL DEFAULT 'APPROVED' CHECK(approval_decision='APPROVED'),
  group_id uuid NOT NULL,
  group_assignment_id uuid NOT NULL,
  split text NOT NULL CHECK (split IN ('TRAIN', 'VAL', 'TEST')),
  augmentation_run_id uuid,
  sha256 mlf.sha256 NOT NULL,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, dataset_version_id, canonical_version_id),
  FOREIGN KEY (tenant_id, project_id, dataset_version_id) REFERENCES mlf.dataset_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, annotation_revision_id, canonical_version_id) REFERENCES mlf.annotation_revision (tenant_id, project_id, id, canonical_version_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, approval_id, annotation_revision_id, approval_decision) REFERENCES mlf.review_decision (tenant_id, project_id, id, annotation_revision_id, decision) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, group_assignment_id, group_id, split) REFERENCES mlf.group_assignment (tenant_id, project_id, id, group_id, split) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, augmentation_run_id) REFERENCES mlf.augmentation_run (tenant_id, project_id, id) ON DELETE RESTRICT,
  CHECK(augmentation_run_id IS NULL OR split='TRAIN')
);

CREATE TABLE mlf.dataset_quality (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  dataset_version_id uuid NOT NULL,
  validation_report_id uuid NOT NULL,
  eligible boolean NOT NULL DEFAULT false,
  reason text,
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, dataset_version_id),
  FOREIGN KEY (tenant_id, project_id, dataset_version_id) REFERENCES mlf.dataset_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, validation_report_id) REFERENCES mlf.validation_report (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.validation_job (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  submission_id uuid NOT NULL,
  initiating_session_id uuid NOT NULL,
  actor_id uuid NOT NULL,
  input_sha256 mlf.sha256 NOT NULL,
  deadline timestamptz NOT NULL,
  attempt integer NOT NULL DEFAULT 0 CHECK(attempt>=0),
  status text NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED', 'RUNNING', 'RETRY', 'DONE', 'FAILED')),
  next_at timestamptz NOT NULL,
  worker_generation uuid,
  worker_lease_expires_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, submission_id),
  FOREIGN KEY (tenant_id, project_id, submission_id, actor_id) REFERENCES mlf.submission (tenant_id, project_id, id, actor_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, initiating_session_id, actor_id) REFERENCES mlf.iam_session (tenant_id, id, user_id) ON DELETE RESTRICT,
  CHECK(deadline>created_at),
  CHECK((worker_generation IS NULL)=(worker_lease_expires_at IS NULL))
);

CREATE TABLE mlf.idempotency_record (
  tenant_id uuid NOT NULL,
  id uuid NOT NULL,
  project_id uuid,
  actor_id uuid NOT NULL,
  operation_code text NOT NULL,
  idempotency_key text NOT NULL CHECK(length(idempotency_key) BETWEEN 1 AND 128),
  request_sha256 mlf.sha256 NOT NULL,
  result_ref uuid,
  status text NOT NULL DEFAULT 'RESERVED' CHECK (status IN ('RESERVED', 'COMMITTED', 'FAILED', 'EXPIRED')),
  expires_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, actor_id) REFERENCES mlf.iam_tenant_member (tenant_id, user_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.audit_event (
  tenant_id uuid NOT NULL,
  id uuid NOT NULL,
  project_id uuid,
  actor_id uuid,
  action text NOT NULL,
  resource_id text NOT NULL,
  resource_version text,
  request_id text NOT NULL,
  outcome text NOT NULL CHECK (outcome IN ('SUCCESS', 'DENIED', 'FAILED')),
  occurred_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id) REFERENCES mlf.iam_tenant (id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (actor_id) REFERENCES mlf.iam_user (id) ON DELETE RESTRICT
);

CREATE TABLE mlf.reconciliation_job (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  object_id uuid,
  operation_id mlf.sha256,
  kind text NOT NULL,
  attempt integer NOT NULL DEFAULT 0 CHECK(attempt>=0),
  next_at timestamptz NOT NULL,
  status text NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED', 'RUNNING', 'RETRY', 'DONE', 'FAILED')),
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, object_id) REFERENCES mlf.stored_object (tenant_id, project_id, id) ON DELETE RESTRICT,
  CHECK(num_nonnulls(object_id,operation_id)>=1)
);

CREATE UNIQUE INDEX uq_published_project_taxonomy ON mlf.taxonomy_version(tenant_id,project_id) WHERE status='PUBLISHED';
CREATE UNIQUE INDEX uq_active_group_assignment ON mlf.group_assignment(tenant_id,project_id,group_id) WHERE active;
CREATE UNIQUE INDEX uq_active_task_lease ON mlf.task_lease(tenant_id,project_id,task_id) WHERE status='ACTIVE';
CREATE UNIQUE INDEX uq_idempotency_project ON mlf.idempotency_record(tenant_id,project_id,actor_id,operation_code,idempotency_key) WHERE project_id IS NOT NULL;
CREATE UNIQUE INDEX uq_idempotency_tenant ON mlf.idempotency_record(tenant_id,actor_id,operation_code,idempotency_key) WHERE project_id IS NULL;
CREATE INDEX ix_session_expiry ON mlf.iam_session(tenant_id,user_id,idle_expires_at) WHERE revoked_at IS NULL;
CREATE INDEX ix_login_attempt ON mlf.iam_login_attempt(login_fingerprint,created_at);
CREATE INDEX ix_login_attempt_ip ON mlf.iam_login_attempt(ip_fingerprint,created_at);
CREATE INDEX ix_task_queue ON mlf.task(tenant_id,project_id,status,assignee_id,id);
CREATE INDEX ix_lease_expiry ON mlf.task_lease(expires_at) WHERE status='ACTIVE';
CREATE INDEX ix_source_catalog ON mlf.source_asset(tenant_id,project_id,status,id);
CREATE INDEX ix_source_digest ON mlf.source_version(tenant_id,project_id,sha256);
CREATE INDEX ix_submission_queue ON mlf.submission(tenant_id,project_id,status,created_at,id);
CREATE INDEX ix_validation_job_due ON mlf.validation_job(status,next_at,deadline);
CREATE INDEX ix_reconciliation_job_due ON mlf.reconciliation_job(status,next_at);
CREATE INDEX ix_dataset_dependency ON mlf.dataset_item(tenant_id,project_id,annotation_revision_id,dataset_version_id);
CREATE INDEX ix_dataset_group ON mlf.dataset_item(tenant_id,project_id,group_id,split);
CREATE INDEX ix_audit_scope_time ON mlf.audit_event(tenant_id,project_id,occurred_at,id);
CREATE INDEX ix_staging_expiry ON mlf.upload_session(expires_at) WHERE status IN ('STAGED','UPLOADING','VERIFYING');
CREATE INDEX ix_reservation_expiry ON mlf.canonical_reservation(expires_at) WHERE status='RESERVED';

INSERT INTO mlf.iam_role(code,scope) VALUES
('PLATFORM_ADMIN', 'PLATFORM'),
('TENANT_ADMIN', 'TENANT'),
('PROJECT_MANAGER', 'PROJECT'),
('ANNOTATOR', 'PROJECT'),
('REVIEWER', 'PROJECT'),
('ML_ENGINEER', 'PROJECT');
INSERT INTO mlf.iam_permission(code,predicate) VALUES
('ACCOUNT_STATUS_RESET', 'platform authority or single-tenant account under tenant admin; multi-tenant membership revoke instead; revoke affected sessions'),
('ANNOTATION_READ', 'exact authorized revision; annotator own/assigned task, reviewer related review, engineer approved only'),
('AUDIT_READ', 'tenant admin scoped tenant audit, manager scoped project audit; redacted records'),
('CANONICAL_RESERVE', 'authorized source version and active owned task/lease; exact context and canonical intent'),
('DATASET_BUILD_VALIDATE', 'approved exact revisions, authoritative group, independent validation; no self-authorization of review'),
('DATASET_DOWNLOAD', 'READY and current eligibility/rights, exact manifest/object version'),
('DATASET_QUARANTINE', 'authorized dataset version, reason and CAS; no restore of old READY'),
('DATASET_READ', 'scoped authorized dataset/version; quarantined manifest metadata only under rights'),
('GROUP_READ', 'scoped group and split metadata; no unauthorized source details'),
('GROUP_SPLIT_MANAGE', 'server-owned group assignment CAS, impact check, no VAL/TEST SARA'),
('PLATFORM_TENANT_CREATE', 'platform service tenant only; no implied material access'),
('PROFILE_MANAGE', 'versioned draft/publish CAS, no historical mutation'),
('PROFILE_READ', 'manager version catalog; pinned profiles via context for consumer'),
('PROJECT_CONTEXT_READ', 'API-02 active authenticated user may list only authorized projects (empty if none); API-03 requires active project membership and project role; admin without project role gets no context'),
('PROJECT_CREATE', 'tenant admin creates project in own tenant; project manager does not gain tenant-wide create from project role'),
('PROJECT_MANAGE', 'assigned manager; archive CAS, no mutation of archived project except approved status transition'),
('PROJECT_MEMBER_MANAGE', 'existing tenant member; delegable fixed project role; no self-escalation or last required manager removal without replacement'),
('PROJECT_MEMBER_READ', 'tenant admin scoped membership management or project manager own project; permission preview cannot expose foreign user'),
('PROJECT_READ', 'active project membership; tenant admin management metadata only through separately scoped membership administration'),
('PROJECT_SUMMARY_READ', 'scoped counts only from accessible resources; no foreign aggregate'),
('PUBLIC_CSRF_LOGIN', 'unauthenticated Web bootstrap and login; pre-auth CSRF, same origin, TLS'),
('PUBLIC_LOGIN', 'unauthenticated Desktop bootstrap only; TLS, explicit tenantCode, rate limits'),
('REVIEW_DECIDE', 'independent reviewer, author differs, exact pending receipt/revision and CAS'),
('REVIEW_READ', 'scoped review queue or exact receipt material; no self review decision'),
('REVIEW_REVOKE', 'independent authorized reviewer, exact approved revision, reason and CAS; no author action'),
('ROLE_CATALOG_READ', 'read only fixed templates permitted for actor scope; no custom role mutation'),
('SARA_RESERVE', 'assigned SARA task, owned lease, independently approved base and authoritative TRAIN group; verified original'),
('SESSION_READ', 'active authenticated session; own identity only'),
('SESSION_SELF', 'own session or own password; restricted forced-change session may only change password/logout'),
('SOURCE_QUARANTINE', 'scoped source/version, explicit reason and CAS; no new grants/commits'),
('SOURCE_READ', 'manager scoped catalog, annotator assigned/authorized intake sources, reviewer exact receipt/source, engineer approved material only; quarantine blocks new grants'),
('SOURCE_REGISTER', 'Web manager owns claimed SOURCE_IMPORT for SERVER_IMAGE/VIDEO with uploaded bytes; Desktop annotator owns claimed INTAKE for LOCAL_IMAGE/VIDEO per raw policy; status lookup of own registration remains authorized after old lease expiry; writes require current lease'),
('SUBMISSION_INBOX_READ', 'manager scoped inbox or reviewer review-related inventory; annotator own history separate'),
('SUBMISSION_READ_OWN', 'own scoped submission/status/history; current access required; historical receipt lookup independent of original session/lease; no new mutation authorized'),
('SUBMISSION_WRITE_OWN', 'active owned task/lease, canonical reservation and context; no approval'),
('TASK_LEASE_OWN', 'Desktop annotator owns assigned/eligible ANNOTATION/INTAKE/SARA task; Web manager owns assigned SOURCE_IMPORT only; exact active generation/CAS; no implicit cross-role bypass'),
('TASK_MANAGE', 'scoped manager; create/assign/cancel CAS, no cancellation of committed receipt'),
('TASK_READ', 'manager project inventory, annotator assigned/eligible task, reviewer read only related review task'),
('TAXONOMY_MANAGE', 'versioned draft/publish CAS, no historical mutation'),
('TAXONOMY_READ', 'manager version catalog; annotator/reviewer receive pinned taxonomy via context/review-material'),
('TENANT_LIST', 'platform scoped management catalog; tenant admin own tenant only'),
('TENANT_MEMBER_MANAGE', 'platform initial tenant-admin assignment or tenant admin own scope; no platform role grant, no self-escalation/last-admin removal'),
('TENANT_SESSION_MANAGE', 'target session belongs to managed tenant; platform limited support/provisioning; no token/hash exposure'),
('TENANT_USER_ADMIN', 'tenant admin own tenant; platform only initial tenant provisioning or explicit account support, no material access');
INSERT INTO mlf.iam_role_permission(role_code,permission_code) VALUES
('PLATFORM_ADMIN', 'ACCOUNT_STATUS_RESET'),
('TENANT_ADMIN', 'ACCOUNT_STATUS_RESET'),
('PROJECT_MANAGER', 'ANNOTATION_READ'),
('ANNOTATOR', 'ANNOTATION_READ'),
('REVIEWER', 'ANNOTATION_READ'),
('ML_ENGINEER', 'ANNOTATION_READ'),
('TENANT_ADMIN', 'AUDIT_READ'),
('PROJECT_MANAGER', 'AUDIT_READ'),
('ANNOTATOR', 'CANONICAL_RESERVE'),
('PROJECT_MANAGER', 'DATASET_BUILD_VALIDATE'),
('ML_ENGINEER', 'DATASET_BUILD_VALIDATE'),
('PROJECT_MANAGER', 'DATASET_DOWNLOAD'),
('ML_ENGINEER', 'DATASET_DOWNLOAD'),
('PROJECT_MANAGER', 'DATASET_QUARANTINE'),
('ML_ENGINEER', 'DATASET_QUARANTINE'),
('PROJECT_MANAGER', 'DATASET_READ'),
('ML_ENGINEER', 'DATASET_READ'),
('PROJECT_MANAGER', 'GROUP_READ'),
('ML_ENGINEER', 'GROUP_READ'),
('PROJECT_MANAGER', 'GROUP_SPLIT_MANAGE'),
('PLATFORM_ADMIN', 'PLATFORM_TENANT_CREATE'),
('PROJECT_MANAGER', 'PROFILE_MANAGE'),
('PROJECT_MANAGER', 'PROFILE_READ'),
('PROJECT_MANAGER', 'PROJECT_CONTEXT_READ'),
('ANNOTATOR', 'PROJECT_CONTEXT_READ'),
('REVIEWER', 'PROJECT_CONTEXT_READ'),
('ML_ENGINEER', 'PROJECT_CONTEXT_READ'),
('TENANT_ADMIN', 'PROJECT_CREATE'),
('PROJECT_MANAGER', 'PROJECT_MANAGE'),
('TENANT_ADMIN', 'PROJECT_MEMBER_MANAGE'),
('PROJECT_MANAGER', 'PROJECT_MEMBER_MANAGE'),
('TENANT_ADMIN', 'PROJECT_MEMBER_READ'),
('PROJECT_MANAGER', 'PROJECT_MEMBER_READ'),
('PROJECT_MANAGER', 'PROJECT_READ'),
('ANNOTATOR', 'PROJECT_READ'),
('REVIEWER', 'PROJECT_READ'),
('ML_ENGINEER', 'PROJECT_READ'),
('PROJECT_MANAGER', 'PROJECT_SUMMARY_READ'),
('ANNOTATOR', 'PROJECT_SUMMARY_READ'),
('REVIEWER', 'PROJECT_SUMMARY_READ'),
('ML_ENGINEER', 'PROJECT_SUMMARY_READ'),
('REVIEWER', 'REVIEW_DECIDE'),
('REVIEWER', 'REVIEW_READ'),
('REVIEWER', 'REVIEW_REVOKE'),
('PLATFORM_ADMIN', 'ROLE_CATALOG_READ'),
('TENANT_ADMIN', 'ROLE_CATALOG_READ'),
('PROJECT_MANAGER', 'ROLE_CATALOG_READ'),
('ANNOTATOR', 'SARA_RESERVE'),
('PLATFORM_ADMIN', 'SESSION_READ'),
('TENANT_ADMIN', 'SESSION_READ'),
('PROJECT_MANAGER', 'SESSION_READ'),
('ANNOTATOR', 'SESSION_READ'),
('REVIEWER', 'SESSION_READ'),
('ML_ENGINEER', 'SESSION_READ'),
('PLATFORM_ADMIN', 'SESSION_SELF'),
('TENANT_ADMIN', 'SESSION_SELF'),
('PROJECT_MANAGER', 'SESSION_SELF'),
('ANNOTATOR', 'SESSION_SELF'),
('REVIEWER', 'SESSION_SELF'),
('ML_ENGINEER', 'SESSION_SELF'),
('PROJECT_MANAGER', 'SOURCE_QUARANTINE'),
('PROJECT_MANAGER', 'SOURCE_READ'),
('ANNOTATOR', 'SOURCE_READ'),
('REVIEWER', 'SOURCE_READ'),
('ML_ENGINEER', 'SOURCE_READ'),
('PROJECT_MANAGER', 'SOURCE_REGISTER'),
('ANNOTATOR', 'SOURCE_REGISTER'),
('PROJECT_MANAGER', 'SUBMISSION_INBOX_READ'),
('REVIEWER', 'SUBMISSION_INBOX_READ'),
('ANNOTATOR', 'SUBMISSION_READ_OWN'),
('ANNOTATOR', 'SUBMISSION_WRITE_OWN'),
('ANNOTATOR', 'TASK_LEASE_OWN'),
('PROJECT_MANAGER', 'TASK_MANAGE'),
('PROJECT_MANAGER', 'TASK_READ'),
('ANNOTATOR', 'TASK_READ'),
('REVIEWER', 'TASK_READ'),
('PROJECT_MANAGER', 'TAXONOMY_MANAGE'),
('PROJECT_MANAGER', 'TAXONOMY_READ'),
('PLATFORM_ADMIN', 'TENANT_LIST'),
('TENANT_ADMIN', 'TENANT_LIST'),
('PLATFORM_ADMIN', 'TENANT_MEMBER_MANAGE'),
('TENANT_ADMIN', 'TENANT_MEMBER_MANAGE'),
('PLATFORM_ADMIN', 'TENANT_SESSION_MANAGE'),
('TENANT_ADMIN', 'TENANT_SESSION_MANAGE'),
('PLATFORM_ADMIN', 'TENANT_USER_ADMIN'),
('TENANT_ADMIN', 'TENANT_USER_ADMIN'),
('PLATFORM_ADMIN', 'PROJECT_CONTEXT_READ'),
('TENANT_ADMIN', 'PROJECT_CONTEXT_READ'),
('PROJECT_MANAGER', 'TASK_LEASE_OWN');

CREATE FUNCTION mlf.deny_payload_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'immutable record: %', TG_TABLE_NAME USING ERRCODE='23514';
END;
$$;
CREATE TRIGGER immutable_video_frame BEFORE UPDATE OR DELETE ON mlf.video_frame
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_preparation_run BEFORE UPDATE OR DELETE ON mlf.preparation_run
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_canonical_image BEFORE UPDATE OR DELETE ON mlf.canonical_image
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_canonical_version BEFORE UPDATE OR DELETE ON mlf.canonical_version
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_annotation BEFORE UPDATE OR DELETE ON mlf.annotation
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_annotation_revision BEFORE UPDATE OR DELETE ON mlf.annotation_revision
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_annotation_instance BEFORE UPDATE OR DELETE ON mlf.annotation_instance
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_submission_receipt BEFORE UPDATE OR DELETE ON mlf.submission_receipt
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_review_decision BEFORE UPDATE OR DELETE ON mlf.review_decision
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_augmentation_run BEFORE UPDATE OR DELETE ON mlf.augmentation_run
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_validation_report BEFORE UPDATE OR DELETE ON mlf.validation_report
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_project_context_version BEFORE UPDATE OR DELETE ON mlf.project_context_version
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_project_context_profile BEFORE UPDATE OR DELETE ON mlf.project_context_profile
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_audit_event BEFORE UPDATE OR DELETE ON mlf.audit_event
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();

-- Mutable workflow/state rows require separately qualified application commands and lock ordering.
-- No runtime role grants, default admin account, destructive rollback or external credentials here.

-- Taxonomy snapshots and their query projections are insert-only per draft.
-- Publication may change status/revision only; never exact bytes or identity.
CREATE FUNCTION mlf.guard_taxonomy_version() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'taxonomy history immutable' USING ERRCODE='23514'; END IF;
  IF (to_jsonb(NEW) - 'status' - 'revision') IS DISTINCT FROM (to_jsonb(OLD) - 'status' - 'revision')
     OR NEW.revision <> OLD.revision + 1
     OR NOT ((OLD.status='DRAFT' AND NEW.status='PUBLISHED') OR (OLD.status='PUBLISHED' AND NEW.status='RETIRED')) THEN
    RAISE EXCEPTION 'invalid taxonomy transition' USING ERRCODE='23514';
  END IF;
  IF NEW.status='PUBLISHED' AND EXISTS (
    SELECT 1 FROM mlf.taxonomy_category c
    LEFT JOIN mlf.taxonomy_category p
      ON (p.tenant_id,p.project_id,p.taxonomy_version_id,p.stable_category_id)
       = (c.tenant_id,c.project_id,c.taxonomy_version_id,c.parent_stable_id)
    WHERE (c.tenant_id,c.project_id,c.taxonomy_version_id)=(NEW.tenant_id,NEW.project_id,NEW.id)
      AND c.parent_stable_id IS NOT NULL
      AND p.code IS DISTINCT FROM
          CASE WHEN right(c.code,3)='000' THEN left(c.code,3)||'000000'
               ELSE left(c.code,6)||'000' END
  ) THEN RAISE EXCEPTION 'invalid numeric taxonomy parent' USING ERRCODE='23514'; END IF;
  IF NEW.status='PUBLISHED' AND EXISTS (
    SELECT 1 FROM mlf.taxonomy_category c JOIN mlf.taxonomy_version v
      ON (v.tenant_id,v.project_id,v.id)=(c.tenant_id,c.project_id,c.taxonomy_version_id)
    WHERE (c.tenant_id,c.project_id)=(NEW.tenant_id,NEW.project_id)
      AND v.status IN ('PUBLISHED','RETIRED') AND v.id<>NEW.id
      AND NOT EXISTS (
        SELECT 1 FROM mlf.taxonomy_category n
        WHERE (n.tenant_id,n.project_id,n.taxonomy_version_id)=(NEW.tenant_id,NEW.project_id,NEW.id)
          AND n.stable_category_id=c.stable_category_id AND n.code=c.code
          AND n.coco_id IS NOT DISTINCT FROM c.coco_id AND n.scope=c.scope
          AND (c.active OR NOT n.active)
      )
  ) THEN RAISE EXCEPTION 'historical category identity changed' USING ERRCODE='23514'; END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER guard_taxonomy_version BEFORE UPDATE OR DELETE ON mlf.taxonomy_version
FOR EACH ROW EXECUTE FUNCTION mlf.guard_taxonomy_version();

CREATE FUNCTION mlf.guard_taxonomy_projection_insert() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE state text;
BEGIN
  SELECT status INTO state FROM mlf.taxonomy_version
    WHERE tenant_id=NEW.tenant_id AND project_id=NEW.project_id AND id=NEW.taxonomy_version_id FOR SHARE;
  IF state IS DISTINCT FROM 'DRAFT' THEN RAISE EXCEPTION 'taxonomy projection not draft' USING ERRCODE='23514'; END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER guard_taxonomy_category_insert BEFORE INSERT ON mlf.taxonomy_category
FOR EACH ROW EXECUTE FUNCTION mlf.guard_taxonomy_projection_insert();
CREATE TRIGGER guard_taxonomy_attribute_insert BEFORE INSERT ON mlf.taxonomy_attribute
FOR EACH ROW EXECUTE FUNCTION mlf.guard_taxonomy_projection_insert();
CREATE TRIGGER immutable_taxonomy_category BEFORE UPDATE OR DELETE ON mlf.taxonomy_category
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_taxonomy_attribute BEFORE UPDATE OR DELETE ON mlf.taxonomy_attribute
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
),
  code_profile varchar(32) NOT NULL CHECK (code_profile='H9_333_V1'),
  predecessor_id uuid,
  display_name text NOT NULL CHECK (length(btrim(display_name)) BETWEEN 1 AND 200),
  sha256 mlf.sha256 NOT NULL,
  exact_utf8 bytea NOT NULL CHECK (octet_length(exact_utf8) BETWEEN 1 AND 1048576),
  status text NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'PUBLISHED', 'RETIRED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, taxonomy_id, version_code),
  UNIQUE (tenant_id, project_id, version_code),
  UNIQUE (tenant_id, project_id, id, taxonomy_id),
  FOREIGN KEY (tenant_id, project_id, predecessor_id, taxonomy_id) REFERENCES mlf.taxonomy_version (tenant_id, project_id, id, taxonomy_id) ON DELETE RESTRICT
);

CREATE TABLE mlf.taxonomy_category (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  taxonomy_version_id uuid NOT NULL,
  stable_category_id text NOT NULL CHECK (stable_category_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
  coco_id integer CHECK (coco_id BETWEEN 1 AND 2147483647),
  code varchar(9) NOT NULL CHECK (code ~ '^[0-9]{9}$' AND length(code)=9),
  name text NOT NULL CHECK (length(name)<=200 AND length(btrim(name))>=1),
  scope text NOT NULL CHECK (scope IN ('INSTANCE','MATERIAL','BOTH')),
  assignable boolean NOT NULL,
  active boolean NOT NULL,
  description text NOT NULL CHECK (length(description)<=2000),
  parent_stable_id text,
  CHECK (substring(code from 1 for 3)<>'000'),
  CHECK (substring(code from 4 for 3)<>'000' OR right(code,3)='000'),
  CHECK ((parent_stable_id IS NULL) = (right(code,6)='000')),
  CHECK (assignable OR coco_id IS NULL),
  CHECK (NOT assignable OR scope='MATERIAL' OR coco_id IS NOT NULL),
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, taxonomy_version_id, stable_category_id),
  UNIQUE (tenant_id, project_id, taxonomy_version_id, coco_id),
  UNIQUE (tenant_id, project_id, taxonomy_version_id, code),
  FOREIGN KEY (tenant_id, project_id, taxonomy_version_id) REFERENCES mlf.taxonomy_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, taxonomy_version_id, parent_stable_id) REFERENCES mlf.taxonomy_category (tenant_id, project_id, taxonomy_version_id, stable_category_id) ON DELETE RESTRICT
);

CREATE TABLE mlf.taxonomy_attribute (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  taxonomy_version_id uuid NOT NULL,
  attribute_id text NOT NULL CHECK (attribute_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 200),
  scope text NOT NULL CHECK (scope IN ('MATERIAL','INSTANCE')),
  category_ids jsonb NOT NULL CHECK (jsonb_typeof(category_ids)='array' AND jsonb_array_length(category_ids) BETWEEN 1 AND 2000),
  value_type text NOT NULL CHECK (value_type IN ('ENUM','BOOL','INT','DECIMAL','TEXT')),
  required boolean NOT NULL,
  constraints_json jsonb NOT NULL CHECK (jsonb_typeof(constraints_json)='object'),
  augmentation_policy text NOT NULL DEFAULT 'REVIEW' CHECK (augmentation_policy IN ('REVIEW','INHERIT')),
  CHECK (augmentation_policy<>'INHERIT' OR scope='INSTANCE'),
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, taxonomy_version_id, attribute_id),
  FOREIGN KEY (tenant_id, project_id, taxonomy_version_id) REFERENCES mlf.taxonomy_version (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.profile_version (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  profile_id uuid NOT NULL,
  version_code text NOT NULL,
  profile_type text NOT NULL CHECK (profile_type IN ('PREPARATION', 'VIDEO', 'SARA', 'QC', 'GROUP', 'SPLIT', 'OFFLINE')),
  predecessor_id uuid,
  sha256 mlf.sha256 NOT NULL,
  exact_utf8 bytea NOT NULL CHECK (octet_length(exact_utf8) BETWEEN 1 AND 4194304),
  status text NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'PUBLISHED', 'RETIRED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, profile_id, version_code),
  UNIQUE (tenant_id, project_id, id, profile_type),
  FOREIGN KEY (tenant_id, project_id, predecessor_id) REFERENCES mlf.profile_version (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.project_context_version (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  context_code text NOT NULL,
  taxonomy_version_id uuid NOT NULL,
  raw_policy text NOT NULL CHECK (raw_policy IN ('REQUIRED', 'OPTIONAL', 'DERIVED_ONLY')),
  offline_max_seconds integer NOT NULL CHECK(offline_max_seconds BETWEEN 0 AND 604800),
  sha256 mlf.sha256 NOT NULL,
  policy_json jsonb NOT NULL CHECK(jsonb_typeof(policy_json)='object'),
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, context_code),
  FOREIGN KEY (tenant_id, project_id, taxonomy_version_id) REFERENCES mlf.taxonomy_version (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.project_context_profile (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  context_id uuid NOT NULL,
  profile_version_id uuid NOT NULL,
  profile_type text NOT NULL,
  PRIMARY KEY (tenant_id, project_id, context_id, profile_type),
  FOREIGN KEY (tenant_id, project_id, context_id) REFERENCES mlf.project_context_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, profile_version_id, profile_type) REFERENCES mlf.profile_version (tenant_id, project_id, id, profile_type) ON DELETE RESTRICT
);

CREATE TABLE mlf.project_current_context (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  context_id uuid NOT NULL,
  PRIMARY KEY (tenant_id, project_id),
  FOREIGN KEY (tenant_id, project_id, context_id) REFERENCES mlf.project_context_version (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.observation_group (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  identity_policy text NOT NULL,
  status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'QUARANTINED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.group_assignment (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  group_id uuid NOT NULL,
  policy_version_id uuid NOT NULL,
  split text NOT NULL CHECK (split IN ('UNASSIGNED', 'TRAIN', 'VAL', 'TEST')),
  assignment_revision mlf.revision NOT NULL,
  active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, group_id, assignment_revision),
  UNIQUE (tenant_id, project_id, id, group_id, split),
  FOREIGN KEY (tenant_id, project_id, group_id) REFERENCES mlf.observation_group (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, policy_version_id) REFERENCES mlf.profile_version (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.source_asset (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  origin text NOT NULL CHECK (origin IN ('SERVER_IMAGE', 'SERVER_VIDEO', 'LOCAL_IMAGE', 'LOCAL_VIDEO')),
  display_name text NOT NULL,
  rights_ref text NOT NULL,
  group_id uuid NOT NULL,
  status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'QUARANTINED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, group_id) REFERENCES mlf.observation_group (tenant_id, project_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, id, group_id)
);

CREATE TABLE mlf.source_version (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  source_id uuid NOT NULL,
  version_no mlf.revision NOT NULL,
  sha256 mlf.sha256 NOT NULL,
  size_bytes bigint NOT NULL CHECK(size_bytes>0),
  media_type text NOT NULL,
  verification text NOT NULL CHECK (verification IN ('VERIFIED_BYTES', 'CLIENT_DECLARED_REFERENCE')),
  object_id uuid,
  status text NOT NULL DEFAULT 'REGISTERED' CHECK (status IN ('REGISTERED', 'QUARANTINED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, source_id, version_no),
  UNIQUE (tenant_id, project_id, id, source_id),
  FOREIGN KEY (tenant_id, project_id, source_id) REFERENCES mlf.source_asset (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, object_id) REFERENCES mlf.stored_object (tenant_id, project_id, id) ON DELETE RESTRICT,
  CHECK ((verification='VERIFIED_BYTES' AND object_id IS NOT NULL) OR (verification='CLIENT_DECLARED_REFERENCE' AND object_id IS NULL))
);

CREATE TABLE mlf.task (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  context_id uuid NOT NULL,
  kind text NOT NULL CHECK (kind IN ('ANNOTATION', 'INTAKE', 'SARA', 'SOURCE_IMPORT')),
  status text NOT NULL DEFAULT 'CREATED' CHECK (status IN ('CREATED', 'ASSIGNED', 'CLAIMED', 'SUBMITTED', 'COMPLETED', 'CHANGES_REQUESTED', 'CANCELLED')),
  assignee_id uuid,
  assignment_revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, context_id) REFERENCES mlf.project_context_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, assignee_id) REFERENCES mlf.iam_tenant_member (tenant_id, user_id) ON DELETE RESTRICT
);

CREATE TABLE mlf.task_source (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  task_id uuid NOT NULL,
  source_version_id uuid NOT NULL,
  PRIMARY KEY (tenant_id, project_id, task_id, source_version_id),
  UNIQUE (tenant_id, project_id, task_id),
  FOREIGN KEY (tenant_id, project_id, task_id) REFERENCES mlf.task (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, source_version_id) REFERENCES mlf.source_version (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.task_lease (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  task_id uuid NOT NULL,
  owner_id uuid NOT NULL,
  lease_revision mlf.revision NOT NULL DEFAULT 1,
  expires_at timestamptz NOT NULL,
  status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'RELEASED', 'EXPIRED', 'REVOKED', 'CONSUMED')),
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, task_id, id),
  UNIQUE (tenant_id, project_id, id, task_id, owner_id),
  FOREIGN KEY (tenant_id, project_id, task_id) REFERENCES mlf.task (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, owner_id) REFERENCES mlf.iam_tenant_member (tenant_id, user_id) ON DELETE RESTRICT,
  CHECK(expires_at>created_at)
);

CREATE TABLE mlf.source_registration (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  task_id uuid NOT NULL,
  lease_id uuid NOT NULL,
  actor_id uuid NOT NULL,
  assignment_revision mlf.revision NOT NULL,
  client_source_id text NOT NULL,
  origin text NOT NULL CHECK (origin IN ('SERVER_IMAGE','SERVER_VIDEO','LOCAL_IMAGE','LOCAL_VIDEO')),
  display_name text NOT NULL,
  media_type text NOT NULL,
  rights_ref text NOT NULL,
  receipt_id uuid,
  registered_at timestamptz,
  registered_assignment_revision mlf.revision,
  allocated_source_id uuid NOT NULL,
  allocated_version mlf.revision NOT NULL,
  raw_disposition text NOT NULL CHECK (raw_disposition IN ('UPLOADED', 'REFERENCE_ONLY')),
  sha256 mlf.sha256 NOT NULL,
  size_bytes bigint NOT NULL CHECK(size_bytes>0),
  status text NOT NULL DEFAULT 'STAGED' CHECK (status IN ('STAGED', 'VERIFYING', 'REGISTERED', 'REJECTED', 'CONFLICT', 'EXPIRED')),
  operation_id mlf.sha256 NOT NULL,
  registered_source_version_id uuid,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, actor_id, operation_id),
  UNIQUE (tenant_id, project_id, allocated_source_id, allocated_version),
  FOREIGN KEY (tenant_id, project_id, lease_id, task_id, actor_id) REFERENCES mlf.task_lease (tenant_id, project_id, id, task_id, owner_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, registered_source_version_id) REFERENCES mlf.source_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, receipt_id),
  CHECK ((status='REGISTERED' AND num_nonnulls(registered_source_version_id,receipt_id,registered_at,registered_assignment_revision)=4) OR (status<>'REGISTERED' AND num_nonnulls(registered_source_version_id,receipt_id,registered_at,registered_assignment_revision)=0)),
  CHECK (origin NOT IN ('SERVER_IMAGE','SERVER_VIDEO') OR raw_disposition='UPLOADED')
);

CREATE TABLE mlf.video_frame (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  source_version_id uuid NOT NULL,
  stream_index integer NOT NULL CHECK(stream_index>=0),
  decoded_index bigint NOT NULL CHECK(decoded_index>=0),
  source_pts bigint,
  source_stream_start_pts bigint,
  relative_timestamp_us bigint,
  time_base_numerator integer NOT NULL CHECK(time_base_numerator>0),
  time_base_denominator integer NOT NULL CHECK(time_base_denominator>0),
  timestamp_status text NOT NULL CHECK (timestamp_status IN ('VERIFIED', 'UNVERIFIED')),
  sha256 mlf.sha256 NOT NULL,
  extraction_profile_id uuid NOT NULL,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, source_version_id, stream_index, decoded_index),
  UNIQUE (tenant_id, project_id, id, source_version_id),
  FOREIGN KEY (tenant_id, project_id, source_version_id) REFERENCES mlf.source_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, extraction_profile_id) REFERENCES mlf.profile_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  CHECK (timestamp_status <> 'VERIFIED' OR (source_pts IS NOT NULL AND source_stream_start_pts IS NOT NULL AND relative_timestamp_us IS NOT NULL)),
  CHECK (timestamp_status <> 'UNVERIFIED' OR relative_timestamp_us IS NULL)
);

CREATE TABLE mlf.preparation_run (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  source_version_id uuid NOT NULL,
  frame_id uuid,
  profile_version_id uuid NOT NULL,
  recipe_json jsonb NOT NULL CHECK(jsonb_typeof(recipe_json)='object'),
  sha256 mlf.sha256 NOT NULL,
  engine_version text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, id, source_version_id),
  FOREIGN KEY (tenant_id, project_id, source_version_id) REFERENCES mlf.source_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, frame_id, source_version_id) REFERENCES mlf.video_frame (tenant_id, project_id, id, source_version_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, profile_version_id) REFERENCES mlf.profile_version (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.canonical_image (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  source_id uuid NOT NULL,
  group_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, id, source_id),
  FOREIGN KEY (tenant_id, project_id, source_id, group_id) REFERENCES mlf.source_asset (tenant_id, project_id, id, group_id) ON DELETE RESTRICT
);

CREATE TABLE mlf.canonical_version (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  image_id uuid NOT NULL,
  source_id uuid NOT NULL,
  source_version_id uuid NOT NULL,
  version_no mlf.revision NOT NULL,
  sha256 mlf.sha256 NOT NULL,
  width integer NOT NULL CHECK(width BETWEEN 1 AND 65535),
  height integer NOT NULL CHECK(height BETWEEN 1 AND 65535),
  object_id uuid NOT NULL,
  preparation_run_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, image_id, version_no),
  UNIQUE (tenant_id, project_id, id, image_id),
  FOREIGN KEY (tenant_id, project_id, image_id, source_id) REFERENCES mlf.canonical_image (tenant_id, project_id, id, source_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, source_version_id, source_id) REFERENCES mlf.source_version (tenant_id, project_id, id, source_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, preparation_run_id, source_version_id) REFERENCES mlf.preparation_run (tenant_id, project_id, id, source_version_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, object_id) REFERENCES mlf.stored_object (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.annotation (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  image_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, id, image_id),
  FOREIGN KEY (tenant_id, project_id, image_id) REFERENCES mlf.canonical_image (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.canonical_reservation (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  task_id uuid NOT NULL,
  lease_id uuid NOT NULL,
  actor_id uuid NOT NULL,
  assignment_revision mlf.revision NOT NULL,
  context_id uuid NOT NULL,
  source_version_id uuid NOT NULL,
  client_correlation_id text NOT NULL,
  allocated_image_id uuid NOT NULL,
  allocated_image_version mlf.revision NOT NULL,
  allocated_annotation_id uuid NOT NULL,
  allocated_annotation_revision mlf.revision NOT NULL,
  intent_sha256 mlf.sha256 NOT NULL,
  canonical_sha256 mlf.sha256 NOT NULL,
  width integer NOT NULL CHECK(width BETWEEN 1 AND 65535),
  height integer NOT NULL CHECK(height BETWEEN 1 AND 65535),
  expires_at timestamptz NOT NULL,
  status text NOT NULL DEFAULT 'RESERVED' CHECK (status IN ('RESERVED', 'CONSUMED', 'EXPIRED', 'CANCELLED')),
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, actor_id, client_correlation_id),
  UNIQUE (tenant_id, project_id, allocated_annotation_id, allocated_annotation_revision),
  UNIQUE (tenant_id, project_id, id, task_id, lease_id, actor_id),
  FOREIGN KEY (tenant_id, project_id, lease_id, task_id, actor_id) REFERENCES mlf.task_lease (tenant_id, project_id, id, task_id, owner_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, context_id) REFERENCES mlf.project_context_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, source_version_id) REFERENCES mlf.source_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  CHECK(expires_at>created_at)
);

CREATE TABLE mlf.annotation_revision (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  annotation_id uuid NOT NULL,
  image_id uuid NOT NULL,
  canonical_version_id uuid NOT NULL,
  taxonomy_version_id uuid NOT NULL,
  revision_no mlf.revision NOT NULL,
  manifest_sha256 mlf.sha256 NOT NULL,
  author_id uuid NOT NULL,
  annotation_object_id uuid NOT NULL,
  material_category_ids jsonb NOT NULL CHECK(jsonb_typeof(material_category_ids)='array'),
  material_attributes jsonb NOT NULL CHECK(jsonb_typeof(material_attributes)='object'),
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, annotation_id, revision_no),
  UNIQUE (tenant_id, project_id, id, taxonomy_version_id),
  UNIQUE (tenant_id, project_id, id, author_id),
  UNIQUE (tenant_id, project_id, id, canonical_version_id),
  FOREIGN KEY (tenant_id, project_id, annotation_id, image_id) REFERENCES mlf.annotation (tenant_id, project_id, id, image_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, canonical_version_id, image_id) REFERENCES mlf.canonical_version (tenant_id, project_id, id, image_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, taxonomy_version_id) REFERENCES mlf.taxonomy_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, annotation_object_id) REFERENCES mlf.stored_object (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, author_id) REFERENCES mlf.iam_tenant_member (tenant_id, user_id) ON DELETE RESTRICT
);

CREATE TABLE mlf.annotation_instance (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  annotation_revision_id uuid NOT NULL,
  taxonomy_version_id uuid NOT NULL,
  stable_instance_id uuid NOT NULL,
  category_id text NOT NULL CHECK (category_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$'),
  geometry_type text NOT NULL CHECK (geometry_type IN ('POLYGON', 'MASK_RLE', 'BBOX')),
  geometry_json jsonb NOT NULL CHECK(jsonb_typeof(geometry_json)='object'),
  attributes_json jsonb NOT NULL CHECK(jsonb_typeof(attributes_json)='object'),
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, annotation_revision_id, stable_instance_id),
  FOREIGN KEY (tenant_id, project_id, annotation_revision_id, taxonomy_version_id) REFERENCES mlf.annotation_revision (tenant_id, project_id, id, taxonomy_version_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, taxonomy_version_id, category_id) REFERENCES mlf.taxonomy_category (tenant_id, project_id, taxonomy_version_id, stable_category_id) ON DELETE RESTRICT
);

CREATE TABLE mlf.submission (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  reservation_id uuid NOT NULL,
  task_id uuid NOT NULL,
  lease_id uuid NOT NULL,
  actor_id uuid NOT NULL,
  operation_id mlf.sha256 NOT NULL,
  manifest_sha256 mlf.sha256 NOT NULL,
  package_kind text NOT NULL CHECK (package_kind IN ('BASE', 'SARA')),
  status text NOT NULL DEFAULT 'STAGED' CHECK (status IN ('STAGED', 'VERIFYING', 'ACCEPTED', 'REJECTED', 'CONFLICT', 'EXPIRED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, actor_id, operation_id),
  UNIQUE (tenant_id, project_id, reservation_id),
  UNIQUE (tenant_id, project_id, id, actor_id),
  FOREIGN KEY (tenant_id, project_id, reservation_id, task_id, lease_id, actor_id) REFERENCES mlf.canonical_reservation (tenant_id, project_id, id, task_id, lease_id, actor_id) ON DELETE RESTRICT
);

CREATE TABLE mlf.upload_session (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  actor_id uuid NOT NULL,
  operation_id mlf.sha256 NOT NULL,
  source_registration_id uuid,
  submission_id uuid,
  expected_digest mlf.sha256 NOT NULL,
  status text NOT NULL DEFAULT 'STAGED' CHECK (status IN ('STAGED', 'UPLOADING', 'VERIFYING', 'VERIFIED', 'REJECTED', 'EXPIRED')),
  expires_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, actor_id, operation_id),
  UNIQUE (tenant_id, project_id, source_registration_id),
  UNIQUE (tenant_id, project_id, submission_id),
  FOREIGN KEY (tenant_id, actor_id) REFERENCES mlf.iam_tenant_member (tenant_id, user_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, source_registration_id) REFERENCES mlf.source_registration (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, submission_id) REFERENCES mlf.submission (tenant_id, project_id, id) ON DELETE RESTRICT,
  CHECK (num_nonnulls(source_registration_id,submission_id)=1),
  CHECK(expires_at>created_at)
);

CREATE TABLE mlf.upload_file (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  upload_id uuid NOT NULL,
  relative_path text NOT NULL CHECK(length(relative_path) BETWEEN 1 AND 200),
  sha256 mlf.sha256 NOT NULL,
  size_bytes bigint NOT NULL CHECK(size_bytes>0),
  media_type text NOT NULL,
  staged_object_id uuid,
  verified boolean NOT NULL DEFAULT false,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, upload_id, relative_path),
  FOREIGN KEY (tenant_id, project_id, upload_id) REFERENCES mlf.upload_session (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, staged_object_id) REFERENCES mlf.stored_object (tenant_id, project_id, id) ON DELETE RESTRICT,
  CHECK(NOT verified OR staged_object_id IS NOT NULL)
);

CREATE TABLE mlf.upload_part (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  upload_file_id uuid NOT NULL,
  part_no integer NOT NULL CHECK(part_no BETWEEN 1 AND 10000),
  sha256 mlf.sha256 NOT NULL,
  size_bytes bigint NOT NULL CHECK(size_bytes>0),
  storage_etag text,
  verified boolean NOT NULL DEFAULT false,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, upload_file_id, part_no),
  FOREIGN KEY (tenant_id, project_id, upload_file_id) REFERENCES mlf.upload_file (tenant_id, project_id, id) ON DELETE RESTRICT,
  CHECK(NOT verified OR storage_etag IS NOT NULL)
);

CREATE TABLE mlf.submission_receipt (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  submission_id uuid NOT NULL,
  annotation_revision_id uuid NOT NULL,
  author_id uuid NOT NULL,
  manifest_sha256 mlf.sha256 NOT NULL,
  verified_descriptor_sha256 mlf.sha256 NOT NULL,
  accepted_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, submission_id),
  UNIQUE (tenant_id, project_id, annotation_revision_id),
  UNIQUE (tenant_id, project_id, id, annotation_revision_id, author_id),
  FOREIGN KEY (tenant_id, project_id, submission_id, author_id) REFERENCES mlf.submission (tenant_id, project_id, id, actor_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, annotation_revision_id, author_id) REFERENCES mlf.annotation_revision (tenant_id, project_id, id, author_id) ON DELETE RESTRICT
);

CREATE TABLE mlf.validation_report (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  subject_type text NOT NULL CHECK (subject_type IN ('SUBMISSION', 'DATASET', 'SOURCE', 'SARA')),
  subject_id uuid NOT NULL,
  input_sha256 mlf.sha256 NOT NULL,
  validator_version text NOT NULL,
  validator_digest mlf.sha256 NOT NULL,
  status text NOT NULL CHECK (status IN ('PASS', 'REJECT', 'ERROR')),
  report_object_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, report_object_id) REFERENCES mlf.stored_object (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.review_decision (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  receipt_id uuid NOT NULL,
  annotation_revision_id uuid NOT NULL,
  author_id uuid NOT NULL,
  reviewer_id uuid NOT NULL,
  review_version mlf.revision NOT NULL,
  decision text NOT NULL CHECK (decision IN ('APPROVED', 'CHANGES_REQUESTED', 'REJECTED', 'REVOKED')),
  reason text,
  decided_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, receipt_id, review_version),
  UNIQUE (tenant_id, project_id, id, annotation_revision_id, decision),
  FOREIGN KEY (tenant_id, project_id, receipt_id, annotation_revision_id, author_id) REFERENCES mlf.submission_receipt (tenant_id, project_id, id, annotation_revision_id, author_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, reviewer_id) REFERENCES mlf.iam_tenant_member (tenant_id, user_id) ON DELETE RESTRICT,
  CHECK(reviewer_id<>author_id),
  CHECK(decision='APPROVED' OR (reason IS NOT NULL AND length(btrim(reason))>0))
);

CREATE TABLE mlf.augmentation_run (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  base_annotation_revision_id uuid NOT NULL,
  base_approval_id uuid NOT NULL,
  approval_decision text NOT NULL DEFAULT 'APPROVED' CHECK(approval_decision='APPROVED'),
  source_version_id uuid NOT NULL,
  group_id uuid NOT NULL,
  group_assignment_id uuid NOT NULL,
  split text NOT NULL DEFAULT 'TRAIN' CHECK(split='TRAIN'),
  recipe_sha256 mlf.sha256 NOT NULL,
  coverage_sha256 mlf.sha256 NOT NULL,
  derived_canonical_version_id uuid NOT NULL,
  width integer NOT NULL CHECK(width>0),
  height integer NOT NULL CHECK(height>0),
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, base_annotation_revision_id, recipe_sha256, derived_canonical_version_id),
  UNIQUE (tenant_id, project_id, derived_canonical_version_id),
  FOREIGN KEY (tenant_id, project_id, base_approval_id, base_annotation_revision_id, approval_decision) REFERENCES mlf.review_decision (tenant_id, project_id, id, annotation_revision_id, decision) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, source_version_id) REFERENCES mlf.source_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, group_assignment_id, group_id, split) REFERENCES mlf.group_assignment (tenant_id, project_id, id, group_id, split) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, derived_canonical_version_id) REFERENCES mlf.canonical_version (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.dataset (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  name text NOT NULL,
  status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'ARCHIVED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.dataset_version (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  dataset_id uuid NOT NULL,
  version_code text NOT NULL,
  policy_version_id uuid NOT NULL,
  manifest_sha256 mlf.sha256,
  manifest_object_id uuid,
  status text NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'BUILDING', 'VALIDATING', 'READY', 'REJECTED', 'QUARANTINED')),
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, dataset_id, version_code),
  FOREIGN KEY (tenant_id, project_id, dataset_id) REFERENCES mlf.dataset (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, policy_version_id) REFERENCES mlf.profile_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, manifest_object_id) REFERENCES mlf.stored_object (tenant_id, project_id, id) ON DELETE RESTRICT,
  CHECK((manifest_sha256 IS NULL)=(manifest_object_id IS NULL)),
  CHECK(status NOT IN ('READY','QUARANTINED') OR manifest_sha256 IS NOT NULL)
);

CREATE TABLE mlf.dataset_item (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  dataset_version_id uuid NOT NULL,
  canonical_version_id uuid NOT NULL,
  annotation_revision_id uuid NOT NULL,
  approval_id uuid NOT NULL,
  approval_decision text NOT NULL DEFAULT 'APPROVED' CHECK(approval_decision='APPROVED'),
  group_id uuid NOT NULL,
  group_assignment_id uuid NOT NULL,
  split text NOT NULL CHECK (split IN ('TRAIN', 'VAL', 'TEST')),
  augmentation_run_id uuid,
  sha256 mlf.sha256 NOT NULL,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, dataset_version_id, canonical_version_id),
  FOREIGN KEY (tenant_id, project_id, dataset_version_id) REFERENCES mlf.dataset_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, annotation_revision_id, canonical_version_id) REFERENCES mlf.annotation_revision (tenant_id, project_id, id, canonical_version_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, approval_id, annotation_revision_id, approval_decision) REFERENCES mlf.review_decision (tenant_id, project_id, id, annotation_revision_id, decision) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, group_assignment_id, group_id, split) REFERENCES mlf.group_assignment (tenant_id, project_id, id, group_id, split) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, augmentation_run_id) REFERENCES mlf.augmentation_run (tenant_id, project_id, id) ON DELETE RESTRICT,
  CHECK(augmentation_run_id IS NULL OR split='TRAIN')
);

CREATE TABLE mlf.dataset_quality (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  dataset_version_id uuid NOT NULL,
  validation_report_id uuid NOT NULL,
  eligible boolean NOT NULL DEFAULT false,
  reason text,
  revision mlf.revision NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, dataset_version_id),
  FOREIGN KEY (tenant_id, project_id, dataset_version_id) REFERENCES mlf.dataset_version (tenant_id, project_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, validation_report_id) REFERENCES mlf.validation_report (tenant_id, project_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.validation_job (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  submission_id uuid NOT NULL,
  initiating_session_id uuid NOT NULL,
  actor_id uuid NOT NULL,
  input_sha256 mlf.sha256 NOT NULL,
  deadline timestamptz NOT NULL,
  attempt integer NOT NULL DEFAULT 0 CHECK(attempt>=0),
  status text NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED', 'RUNNING', 'RETRY', 'DONE', 'FAILED')),
  next_at timestamptz NOT NULL,
  worker_generation uuid,
  worker_lease_expires_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  UNIQUE (tenant_id, project_id, submission_id),
  FOREIGN KEY (tenant_id, project_id, submission_id, actor_id) REFERENCES mlf.submission (tenant_id, project_id, id, actor_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, initiating_session_id, actor_id) REFERENCES mlf.iam_session (tenant_id, id, user_id) ON DELETE RESTRICT,
  CHECK(deadline>created_at),
  CHECK((worker_generation IS NULL)=(worker_lease_expires_at IS NULL))
);

CREATE TABLE mlf.idempotency_record (
  tenant_id uuid NOT NULL,
  id uuid NOT NULL,
  project_id uuid,
  actor_id uuid NOT NULL,
  operation_code text NOT NULL,
  idempotency_key text NOT NULL CHECK(length(idempotency_key) BETWEEN 1 AND 128),
  request_sha256 mlf.sha256 NOT NULL,
  result_ref uuid,
  status text NOT NULL DEFAULT 'RESERVED' CHECK (status IN ('RESERVED', 'COMMITTED', 'FAILED', 'EXPIRED')),
  expires_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, actor_id) REFERENCES mlf.iam_tenant_member (tenant_id, user_id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT
);

CREATE TABLE mlf.audit_event (
  tenant_id uuid NOT NULL,
  id uuid NOT NULL,
  project_id uuid,
  actor_id uuid,
  action text NOT NULL,
  resource_id text NOT NULL,
  resource_version text,
  request_id text NOT NULL,
  outcome text NOT NULL CHECK (outcome IN ('SUCCESS', 'DENIED', 'FAILED')),
  occurred_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id) REFERENCES mlf.iam_tenant (id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (actor_id) REFERENCES mlf.iam_user (id) ON DELETE RESTRICT
);

CREATE TABLE mlf.reconciliation_job (
  tenant_id uuid NOT NULL,
  project_id uuid NOT NULL,
  id uuid NOT NULL,
  object_id uuid,
  operation_id mlf.sha256,
  kind text NOT NULL,
  attempt integer NOT NULL DEFAULT 0 CHECK(attempt>=0),
  next_at timestamptz NOT NULL,
  status text NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED', 'RUNNING', 'RETRY', 'DONE', 'FAILED')),
  created_at timestamptz NOT NULL DEFAULT current_timestamp,
  PRIMARY KEY (tenant_id, project_id, id),
  FOREIGN KEY (tenant_id, project_id) REFERENCES mlf.project (tenant_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (tenant_id, project_id, object_id) REFERENCES mlf.stored_object (tenant_id, project_id, id) ON DELETE RESTRICT,
  CHECK(num_nonnulls(object_id,operation_id)>=1)
);

CREATE UNIQUE INDEX uq_published_project_taxonomy ON mlf.taxonomy_version(tenant_id,project_id) WHERE status='PUBLISHED';
CREATE UNIQUE INDEX uq_active_group_assignment ON mlf.group_assignment(tenant_id,project_id,group_id) WHERE active;
CREATE UNIQUE INDEX uq_active_task_lease ON mlf.task_lease(tenant_id,project_id,task_id) WHERE status='ACTIVE';
CREATE UNIQUE INDEX uq_idempotency_project ON mlf.idempotency_record(tenant_id,project_id,actor_id,operation_code,idempotency_key) WHERE project_id IS NOT NULL;
CREATE UNIQUE INDEX uq_idempotency_tenant ON mlf.idempotency_record(tenant_id,actor_id,operation_code,idempotency_key) WHERE project_id IS NULL;
CREATE INDEX ix_session_expiry ON mlf.iam_session(tenant_id,user_id,idle_expires_at) WHERE revoked_at IS NULL;
CREATE INDEX ix_login_attempt ON mlf.iam_login_attempt(login_fingerprint,created_at);
CREATE INDEX ix_login_attempt_ip ON mlf.iam_login_attempt(ip_fingerprint,created_at);
CREATE INDEX ix_task_queue ON mlf.task(tenant_id,project_id,status,assignee_id,id);
CREATE INDEX ix_lease_expiry ON mlf.task_lease(expires_at) WHERE status='ACTIVE';
CREATE INDEX ix_source_catalog ON mlf.source_asset(tenant_id,project_id,status,id);
CREATE INDEX ix_source_digest ON mlf.source_version(tenant_id,project_id,sha256);
CREATE INDEX ix_submission_queue ON mlf.submission(tenant_id,project_id,status,created_at,id);
CREATE INDEX ix_validation_job_due ON mlf.validation_job(status,next_at,deadline);
CREATE INDEX ix_reconciliation_job_due ON mlf.reconciliation_job(status,next_at);
CREATE INDEX ix_dataset_dependency ON mlf.dataset_item(tenant_id,project_id,annotation_revision_id,dataset_version_id);
CREATE INDEX ix_dataset_group ON mlf.dataset_item(tenant_id,project_id,group_id,split);
CREATE INDEX ix_audit_scope_time ON mlf.audit_event(tenant_id,project_id,occurred_at,id);
CREATE INDEX ix_staging_expiry ON mlf.upload_session(expires_at) WHERE status IN ('STAGED','UPLOADING','VERIFYING');
CREATE INDEX ix_reservation_expiry ON mlf.canonical_reservation(expires_at) WHERE status='RESERVED';

INSERT INTO mlf.iam_role(code,scope) VALUES
('PLATFORM_ADMIN', 'PLATFORM'),
('TENANT_ADMIN', 'TENANT'),
('PROJECT_MANAGER', 'PROJECT'),
('ANNOTATOR', 'PROJECT'),
('REVIEWER', 'PROJECT'),
('ML_ENGINEER', 'PROJECT');
INSERT INTO mlf.iam_permission(code,predicate) VALUES
('ACCOUNT_STATUS_RESET', 'platform authority or single-tenant account under tenant admin; multi-tenant membership revoke instead; revoke affected sessions'),
('ANNOTATION_READ', 'exact authorized revision; annotator own/assigned task, reviewer related review, engineer approved only'),
('AUDIT_READ', 'tenant admin scoped tenant audit, manager scoped project audit; redacted records'),
('CANONICAL_RESERVE', 'authorized source version and active owned task/lease; exact context and canonical intent'),
('DATASET_BUILD_VALIDATE', 'approved exact revisions, authoritative group, independent validation; no self-authorization of review'),
('DATASET_DOWNLOAD', 'READY and current eligibility/rights, exact manifest/object version'),
('DATASET_QUARANTINE', 'authorized dataset version, reason and CAS; no restore of old READY'),
('DATASET_READ', 'scoped authorized dataset/version; quarantined manifest metadata only under rights'),
('GROUP_READ', 'scoped group and split metadata; no unauthorized source details'),
('GROUP_SPLIT_MANAGE', 'server-owned group assignment CAS, impact check, no VAL/TEST SARA'),
('PLATFORM_TENANT_CREATE', 'platform service tenant only; no implied material access'),
('PROFILE_MANAGE', 'versioned draft/publish CAS, no historical mutation'),
('PROFILE_READ', 'manager version catalog; pinned profiles via context for consumer'),
('PROJECT_CONTEXT_READ', 'API-02 active authenticated user may list only authorized projects (empty if none); API-03 requires active project membership and project role; admin without project role gets no context'),
('PROJECT_CREATE', 'tenant admin creates project in own tenant; project manager does not gain tenant-wide create from project role'),
('PROJECT_MANAGE', 'assigned manager; archive CAS, no mutation of archived project except approved status transition'),
('PROJECT_MEMBER_MANAGE', 'existing tenant member; delegable fixed project role; no self-escalation or last required manager removal without replacement'),
('PROJECT_MEMBER_READ', 'tenant admin scoped membership management or project manager own project; permission preview cannot expose foreign user'),
('PROJECT_READ', 'active project membership; tenant admin management metadata only through separately scoped membership administration'),
('PROJECT_SUMMARY_READ', 'scoped counts only from accessible resources; no foreign aggregate'),
('PUBLIC_CSRF_LOGIN', 'unauthenticated Web bootstrap and login; pre-auth CSRF, same origin, TLS'),
('PUBLIC_LOGIN', 'unauthenticated Desktop bootstrap only; TLS, explicit tenantCode, rate limits'),
('REVIEW_DECIDE', 'independent reviewer, author differs, exact pending receipt/revision and CAS'),
('REVIEW_READ', 'scoped review queue or exact receipt material; no self review decision'),
('REVIEW_REVOKE', 'independent authorized reviewer, exact approved revision, reason and CAS; no author action'),
('ROLE_CATALOG_READ', 'read only fixed templates permitted for actor scope; no custom role mutation'),
('SARA_RESERVE', 'assigned SARA task, owned lease, independently approved base and authoritative TRAIN group; verified original'),
('SESSION_READ', 'active authenticated session; own identity only'),
('SESSION_SELF', 'own session or own password; restricted forced-change session may only change password/logout'),
('SOURCE_QUARANTINE', 'scoped source/version, explicit reason and CAS; no new grants/commits'),
('SOURCE_READ', 'manager scoped catalog, annotator assigned/authorized intake sources, reviewer exact receipt/source, engineer approved material only; quarantine blocks new grants'),
('SOURCE_REGISTER', 'Web manager owns claimed SOURCE_IMPORT for SERVER_IMAGE/VIDEO with uploaded bytes; Desktop annotator owns claimed INTAKE for LOCAL_IMAGE/VIDEO per raw policy; status lookup of own registration remains authorized after old lease expiry; writes require current lease'),
('SUBMISSION_INBOX_READ', 'manager scoped inbox or reviewer review-related inventory; annotator own history separate'),
('SUBMISSION_READ_OWN', 'own scoped submission/status/history; current access required; historical receipt lookup independent of original session/lease; no new mutation authorized'),
('SUBMISSION_WRITE_OWN', 'active owned task/lease, canonical reservation and context; no approval'),
('TASK_LEASE_OWN', 'Desktop annotator owns assigned/eligible ANNOTATION/INTAKE/SARA task; Web manager owns assigned SOURCE_IMPORT only; exact active generation/CAS; no implicit cross-role bypass'),
('TASK_MANAGE', 'scoped manager; create/assign/cancel CAS, no cancellation of committed receipt'),
('TASK_READ', 'manager project inventory, annotator assigned/eligible task, reviewer read only related review task'),
('TAXONOMY_MANAGE', 'versioned draft/publish CAS, no historical mutation'),
('TAXONOMY_READ', 'manager version catalog; annotator/reviewer receive pinned taxonomy via context/review-material'),
('TENANT_LIST', 'platform scoped management catalog; tenant admin own tenant only'),
('TENANT_MEMBER_MANAGE', 'platform initial tenant-admin assignment or tenant admin own scope; no platform role grant, no self-escalation/last-admin removal'),
('TENANT_SESSION_MANAGE', 'target session belongs to managed tenant; platform limited support/provisioning; no token/hash exposure'),
('TENANT_USER_ADMIN', 'tenant admin own tenant; platform only initial tenant provisioning or explicit account support, no material access');
INSERT INTO mlf.iam_role_permission(role_code,permission_code) VALUES
('PLATFORM_ADMIN', 'ACCOUNT_STATUS_RESET'),
('TENANT_ADMIN', 'ACCOUNT_STATUS_RESET'),
('PROJECT_MANAGER', 'ANNOTATION_READ'),
('ANNOTATOR', 'ANNOTATION_READ'),
('REVIEWER', 'ANNOTATION_READ'),
('ML_ENGINEER', 'ANNOTATION_READ'),
('TENANT_ADMIN', 'AUDIT_READ'),
('PROJECT_MANAGER', 'AUDIT_READ'),
('ANNOTATOR', 'CANONICAL_RESERVE'),
('PROJECT_MANAGER', 'DATASET_BUILD_VALIDATE'),
('ML_ENGINEER', 'DATASET_BUILD_VALIDATE'),
('PROJECT_MANAGER', 'DATASET_DOWNLOAD'),
('ML_ENGINEER', 'DATASET_DOWNLOAD'),
('PROJECT_MANAGER', 'DATASET_QUARANTINE'),
('ML_ENGINEER', 'DATASET_QUARANTINE'),
('PROJECT_MANAGER', 'DATASET_READ'),
('ML_ENGINEER', 'DATASET_READ'),
('PROJECT_MANAGER', 'GROUP_READ'),
('ML_ENGINEER', 'GROUP_READ'),
('PROJECT_MANAGER', 'GROUP_SPLIT_MANAGE'),
('PLATFORM_ADMIN', 'PLATFORM_TENANT_CREATE'),
('PROJECT_MANAGER', 'PROFILE_MANAGE'),
('PROJECT_MANAGER', 'PROFILE_READ'),
('PROJECT_MANAGER', 'PROJECT_CONTEXT_READ'),
('ANNOTATOR', 'PROJECT_CONTEXT_READ'),
('REVIEWER', 'PROJECT_CONTEXT_READ'),
('ML_ENGINEER', 'PROJECT_CONTEXT_READ'),
('TENANT_ADMIN', 'PROJECT_CREATE'),
('PROJECT_MANAGER', 'PROJECT_MANAGE'),
('TENANT_ADMIN', 'PROJECT_MEMBER_MANAGE'),
('PROJECT_MANAGER', 'PROJECT_MEMBER_MANAGE'),
('TENANT_ADMIN', 'PROJECT_MEMBER_READ'),
('PROJECT_MANAGER', 'PROJECT_MEMBER_READ'),
('PROJECT_MANAGER', 'PROJECT_READ'),
('ANNOTATOR', 'PROJECT_READ'),
('REVIEWER', 'PROJECT_READ'),
('ML_ENGINEER', 'PROJECT_READ'),
('PROJECT_MANAGER', 'PROJECT_SUMMARY_READ'),
('ANNOTATOR', 'PROJECT_SUMMARY_READ'),
('REVIEWER', 'PROJECT_SUMMARY_READ'),
('ML_ENGINEER', 'PROJECT_SUMMARY_READ'),
('REVIEWER', 'REVIEW_DECIDE'),
('REVIEWER', 'REVIEW_READ'),
('REVIEWER', 'REVIEW_REVOKE'),
('PLATFORM_ADMIN', 'ROLE_CATALOG_READ'),
('TENANT_ADMIN', 'ROLE_CATALOG_READ'),
('PROJECT_MANAGER', 'ROLE_CATALOG_READ'),
('ANNOTATOR', 'SARA_RESERVE'),
('PLATFORM_ADMIN', 'SESSION_READ'),
('TENANT_ADMIN', 'SESSION_READ'),
('PROJECT_MANAGER', 'SESSION_READ'),
('ANNOTATOR', 'SESSION_READ'),
('REVIEWER', 'SESSION_READ'),
('ML_ENGINEER', 'SESSION_READ'),
('PLATFORM_ADMIN', 'SESSION_SELF'),
('TENANT_ADMIN', 'SESSION_SELF'),
('PROJECT_MANAGER', 'SESSION_SELF'),
('ANNOTATOR', 'SESSION_SELF'),
('REVIEWER', 'SESSION_SELF'),
('ML_ENGINEER', 'SESSION_SELF'),
('PROJECT_MANAGER', 'SOURCE_QUARANTINE'),
('PROJECT_MANAGER', 'SOURCE_READ'),
('ANNOTATOR', 'SOURCE_READ'),
('REVIEWER', 'SOURCE_READ'),
('ML_ENGINEER', 'SOURCE_READ'),
('PROJECT_MANAGER', 'SOURCE_REGISTER'),
('ANNOTATOR', 'SOURCE_REGISTER'),
('PROJECT_MANAGER', 'SUBMISSION_INBOX_READ'),
('REVIEWER', 'SUBMISSION_INBOX_READ'),
('ANNOTATOR', 'SUBMISSION_READ_OWN'),
('ANNOTATOR', 'SUBMISSION_WRITE_OWN'),
('ANNOTATOR', 'TASK_LEASE_OWN'),
('PROJECT_MANAGER', 'TASK_MANAGE'),
('PROJECT_MANAGER', 'TASK_READ'),
('ANNOTATOR', 'TASK_READ'),
('REVIEWER', 'TASK_READ'),
('PROJECT_MANAGER', 'TAXONOMY_MANAGE'),
('PROJECT_MANAGER', 'TAXONOMY_READ'),
('PLATFORM_ADMIN', 'TENANT_LIST'),
('TENANT_ADMIN', 'TENANT_LIST'),
('PLATFORM_ADMIN', 'TENANT_MEMBER_MANAGE'),
('TENANT_ADMIN', 'TENANT_MEMBER_MANAGE'),
('PLATFORM_ADMIN', 'TENANT_SESSION_MANAGE'),
('TENANT_ADMIN', 'TENANT_SESSION_MANAGE'),
('PLATFORM_ADMIN', 'TENANT_USER_ADMIN'),
('TENANT_ADMIN', 'TENANT_USER_ADMIN'),
('PLATFORM_ADMIN', 'PROJECT_CONTEXT_READ'),
('TENANT_ADMIN', 'PROJECT_CONTEXT_READ'),
('PROJECT_MANAGER', 'TASK_LEASE_OWN');

CREATE FUNCTION mlf.deny_payload_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'immutable record: %', TG_TABLE_NAME USING ERRCODE='23514';
END;
$$;
CREATE TRIGGER immutable_video_frame BEFORE UPDATE OR DELETE ON mlf.video_frame
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_preparation_run BEFORE UPDATE OR DELETE ON mlf.preparation_run
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_canonical_image BEFORE UPDATE OR DELETE ON mlf.canonical_image
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_canonical_version BEFORE UPDATE OR DELETE ON mlf.canonical_version
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_annotation BEFORE UPDATE OR DELETE ON mlf.annotation
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_annotation_revision BEFORE UPDATE OR DELETE ON mlf.annotation_revision
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_annotation_instance BEFORE UPDATE OR DELETE ON mlf.annotation_instance
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_submission_receipt BEFORE UPDATE OR DELETE ON mlf.submission_receipt
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_review_decision BEFORE UPDATE OR DELETE ON mlf.review_decision
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_augmentation_run BEFORE UPDATE OR DELETE ON mlf.augmentation_run
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_validation_report BEFORE UPDATE OR DELETE ON mlf.validation_report
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_project_context_version BEFORE UPDATE OR DELETE ON mlf.project_context_version
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_project_context_profile BEFORE UPDATE OR DELETE ON mlf.project_context_profile
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_audit_event BEFORE UPDATE OR DELETE ON mlf.audit_event
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();

-- Mutable workflow/state rows require separately qualified application commands and lock ordering.
-- No runtime role grants, default admin account, destructive rollback or external credentials here.

-- Taxonomy snapshots and their query projections are insert-only per draft.
-- Publication may change status/revision only; never exact bytes or identity.
CREATE FUNCTION mlf.guard_taxonomy_version() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'taxonomy history immutable' USING ERRCODE='23514'; END IF;
  IF (to_jsonb(NEW) - 'status' - 'revision') IS DISTINCT FROM (to_jsonb(OLD) - 'status' - 'revision')
     OR NEW.revision <> OLD.revision + 1
     OR NOT ((OLD.status='DRAFT' AND NEW.status='PUBLISHED') OR (OLD.status='PUBLISHED' AND NEW.status='RETIRED')) THEN
    RAISE EXCEPTION 'invalid taxonomy transition' USING ERRCODE='23514';
  END IF;
  IF NEW.status='PUBLISHED' AND EXISTS (
    SELECT 1 FROM mlf.taxonomy_category c
    LEFT JOIN mlf.taxonomy_category p
      ON (p.tenant_id,p.project_id,p.taxonomy_version_id,p.stable_category_id)
       = (c.tenant_id,c.project_id,c.taxonomy_version_id,c.parent_stable_id)
    WHERE (c.tenant_id,c.project_id,c.taxonomy_version_id)=(NEW.tenant_id,NEW.project_id,NEW.id)
      AND c.parent_stable_id IS NOT NULL
      AND p.code IS DISTINCT FROM
          CASE WHEN right(c.code,3)='000' THEN left(c.code,3)||'000000'
               ELSE left(c.code,6)||'000' END
  ) THEN RAISE EXCEPTION 'invalid numeric taxonomy parent' USING ERRCODE='23514'; END IF;
  IF NEW.status='PUBLISHED' AND EXISTS (
    SELECT 1 FROM mlf.taxonomy_category c JOIN mlf.taxonomy_version v
      ON (v.tenant_id,v.project_id,v.id)=(c.tenant_id,c.project_id,c.taxonomy_version_id)
    WHERE (c.tenant_id,c.project_id)=(NEW.tenant_id,NEW.project_id)
      AND v.status IN ('PUBLISHED','RETIRED') AND v.id<>NEW.id
      AND NOT EXISTS (
        SELECT 1 FROM mlf.taxonomy_category n
        WHERE (n.tenant_id,n.project_id,n.taxonomy_version_id)=(NEW.tenant_id,NEW.project_id,NEW.id)
          AND n.stable_category_id=c.stable_category_id AND n.code=c.code
          AND n.coco_id IS NOT DISTINCT FROM c.coco_id AND n.scope=c.scope
          AND (c.active OR NOT n.active)
      )
  ) THEN RAISE EXCEPTION 'historical category identity changed' USING ERRCODE='23514'; END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER guard_taxonomy_version BEFORE UPDATE OR DELETE ON mlf.taxonomy_version
FOR EACH ROW EXECUTE FUNCTION mlf.guard_taxonomy_version();

CREATE FUNCTION mlf.guard_taxonomy_projection_insert() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE state text;
BEGIN
  SELECT status INTO state FROM mlf.taxonomy_version
    WHERE tenant_id=NEW.tenant_id AND project_id=NEW.project_id AND id=NEW.taxonomy_version_id FOR SHARE;
  IF state IS DISTINCT FROM 'DRAFT' THEN RAISE EXCEPTION 'taxonomy projection not draft' USING ERRCODE='23514'; END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER guard_taxonomy_category_insert BEFORE INSERT ON mlf.taxonomy_category
FOR EACH ROW EXECUTE FUNCTION mlf.guard_taxonomy_projection_insert();
CREATE TRIGGER guard_taxonomy_attribute_insert BEFORE INSERT ON mlf.taxonomy_attribute
FOR EACH ROW EXECUTE FUNCTION mlf.guard_taxonomy_projection_insert();
CREATE TRIGGER immutable_taxonomy_category BEFORE UPDATE OR DELETE ON mlf.taxonomy_category
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
CREATE TRIGGER immutable_taxonomy_attribute BEFORE UPDATE OR DELETE ON mlf.taxonomy_attribute
FOR EACH ROW EXECUTE FUNCTION mlf.deny_payload_mutation();
