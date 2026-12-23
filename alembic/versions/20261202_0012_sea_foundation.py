"""Sea resource foundation with guarded rollback (PostgreSQL)."""
from alembic import op
import sqlalchemy as sa

revision = "20261202_0012"
down_revision = "20261127_0011"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute("SET LOCAL statement_timeout = '45s'")
    op.add_column("fishing_spots", sa.Column("water_environment", sa.String(12)))
    op.create_check_constraint("ck_spot_environment", "fishing_spots",
                               "water_environment IN ('freshwater','saltwater','brackish')")
    op.create_index("ix_catch_spot_date_id", "catch_logs", ["spot_id", "fishing_at", "id"])
    op.execute("""CREATE TABLE sea_areas (
	id SERIAL NOT NULL, 
	code VARCHAR(60) NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	parent_id INTEGER, 
	PRIMARY KEY (id), 
	UNIQUE (code), 
	FOREIGN KEY(parent_id) REFERENCES sea_areas (id)
)""")
    op.execute("""CREATE TABLE sea_regions (
	id SERIAL NOT NULL, 
	code VARCHAR(60) NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	kind VARCHAR(24) NOT NULL, 
	parent_id INTEGER, 
	province VARCHAR(50), 
	city VARCHAR(50), 
	district VARCHAR(50), 
	PRIMARY KEY (id), 
	UNIQUE (code), 
	FOREIGN KEY(parent_id) REFERENCES sea_regions (id)
)""")
    op.execute("""CREATE TABLE boat_operators (
	id SERIAL NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	region_id INTEGER, 
	introduction TEXT, 
	operating_status VARCHAR(30) NOT NULL, 
	verification_status VARCHAR(30) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(region_id) REFERENCES sea_regions (id)
)""")
    op.execute("""CREATE TABLE fish_species_aliases (
	id SERIAL NOT NULL, 
	species_id INTEGER NOT NULL, 
	region_scope VARCHAR(60) NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	normalized_name VARCHAR(120) NOT NULL, 
	source VARCHAR(500) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (species_id, region_scope, normalized_name), 
	FOREIGN KEY(species_id) REFERENCES fish_species (id)
)""")
    op.execute('CREATE INDEX ix_fish_species_aliases_normalized_name ON fish_species_aliases (normalized_name)')
    op.execute("""CREATE TABLE sea_area_regions (
	area_id INTEGER NOT NULL, 
	region_id INTEGER NOT NULL, 
	PRIMARY KEY (area_id, region_id), 
	FOREIGN KEY(area_id) REFERENCES sea_areas (id), 
	FOREIGN KEY(region_id) REFERENCES sea_regions (id)
)""")
    op.execute("""CREATE TABLE spot_media_assets (
	key VARCHAR(32) NOT NULL, 
	owner_id INTEGER NOT NULL, 
	kind VARCHAR(12) NOT NULL, 
	approved BOOLEAN NOT NULL, 
	consent BOOLEAN NOT NULL, 
	PRIMARY KEY (key), 
	FOREIGN KEY(owner_id) REFERENCES users (id)
)""")
    op.execute("""CREATE TABLE fishing_boats (
	id SERIAL NOT NULL, 
	operator_id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	boat_type VARCHAR(60), 
	length_m NUMERIC(7, 2), 
	width_m NUMERIC(7, 2), 
	horsepower NUMERIC(9, 2), 
	passenger_capacity INTEGER, 
	registration_notes TEXT, 
	safety_equipment TEXT, 
	communications TEXT, 
	fish_finder TEXT, 
	other_equipment TEXT, 
	active BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (passenger_capacity IS NULL OR passenger_capacity >= 0), 
	FOREIGN KEY(operator_id) REFERENCES boat_operators (id)
)""")
    op.execute('CREATE INDEX ix_fishing_boats_operator_id ON fishing_boats (operator_id)')
    op.execute("""CREATE TABLE sea_spot_profiles (
	spot_id INTEGER NOT NULL, 
	area_id INTEGER, 
	region_id INTEGER, 
	island_id INTEGER, 
	role VARCHAR(30) NOT NULL, 
	depth_min_m NUMERIC(8, 2), 
	depth_max_m NUMERIC(8, 2), 
	seabed TEXT, 
	terrain TEXT, 
	current_notes TEXT, 
	tide_conditions TEXT, 
	techniques TEXT, 
	equipment TEXT, 
	precautions TEXT, 
	history_notes TEXT, 
	PRIMARY KEY (spot_id), 
	CHECK (depth_min_m IS NULL OR depth_min_m >= 0), 
	CHECK (depth_max_m IS NULL OR depth_max_m >= COALESCE(depth_min_m, 0)), 
	FOREIGN KEY(spot_id) REFERENCES fishing_spots (id), 
	FOREIGN KEY(area_id) REFERENCES sea_areas (id), 
	FOREIGN KEY(region_id) REFERENCES sea_regions (id), 
	FOREIGN KEY(island_id) REFERENCES sea_regions (id)
)""")
    op.execute('CREATE INDEX ix_sea_spot_profiles_area_id ON sea_spot_profiles (area_id)')
    op.execute('CREATE INDEX ix_sea_spot_profiles_region_id ON sea_spot_profiles (region_id)')
    op.execute("""CREATE TABLE spot_sources (
	id SERIAL NOT NULL, 
	spot_id INTEGER NOT NULL, 
	kind VARCHAR(30) NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	url VARCHAR(2000) NOT NULL, 
	published_on DATE, 
	notes TEXT, 
	PRIMARY KEY (id), 
	FOREIGN KEY(spot_id) REFERENCES fishing_spots (id)
)""")
    op.execute('CREATE INDEX ix_spot_sources_spot_id ON spot_sources (spot_id)')
    op.execute("""CREATE TABLE catch_publications (
	log_id INTEGER NOT NULL, 
	consent BOOLEAN NOT NULL, 
	reviewer_id INTEGER, 
	PRIMARY KEY (log_id), 
	FOREIGN KEY(log_id) REFERENCES catch_logs (id) ON DELETE CASCADE, 
	FOREIGN KEY(reviewer_id) REFERENCES users (id)
)""")
    op.execute("""CREATE TABLE charter_services (
	id SERIAL NOT NULL, 
	boat_id INTEGER NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	region_id INTEGER, 
	duration_minutes INTEGER, 
	passengers INTEGER, 
	included TEXT, 
	excluded TEXT, 
	booking_notes TEXT, 
	active BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(boat_id) REFERENCES fishing_boats (id), 
	FOREIGN KEY(region_id) REFERENCES sea_regions (id)
)""")
    op.execute('CREATE INDEX ix_charter_services_boat_id ON charter_services (boat_id)')
    op.execute("""CREATE TABLE sea_spot_methods (
	spot_id INTEGER NOT NULL, 
	method VARCHAR(30) NOT NULL, 
	PRIMARY KEY (spot_id, method), 
	FOREIGN KEY(spot_id) REFERENCES sea_spot_profiles (spot_id)
)""")
    op.execute('CREATE INDEX ix_sea_spot_methods_method ON sea_spot_methods (method)')
    op.execute("""CREATE TABLE sea_spot_months (
	spot_id INTEGER NOT NULL, 
	month INTEGER NOT NULL, 
	PRIMARY KEY (spot_id, month), 
	CHECK (month BETWEEN 1 AND 12), 
	FOREIGN KEY(spot_id) REFERENCES sea_spot_profiles (spot_id)
)""")
    op.execute("""CREATE TABLE sea_spot_species (
	spot_id INTEGER NOT NULL, 
	species_id INTEGER NOT NULL, 
	PRIMARY KEY (spot_id, species_id), 
	FOREIGN KEY(spot_id) REFERENCES sea_spot_profiles (spot_id), 
	FOREIGN KEY(species_id) REFERENCES fish_species (id)
)""")
    op.execute('CREATE INDEX ix_sea_spot_species_species_id ON sea_spot_species (species_id)')
    op.execute("""CREATE TABLE sea_spot_types (
	spot_id INTEGER NOT NULL, 
	kind VARCHAR(30) NOT NULL, 
	PRIMARY KEY (spot_id, kind), 
	FOREIGN KEY(spot_id) REFERENCES sea_spot_profiles (spot_id)
)""")
    op.execute('CREATE INDEX ix_sea_spot_types_kind ON sea_spot_types (kind)')
    op.execute("""CREATE TABLE spot_private_positions (
	spot_id INTEGER NOT NULL, 
	source_id INTEGER NOT NULL, 
	latitude NUMERIC(10, 6) NOT NULL, 
	longitude NUMERIC(10, 6) NOT NULL, 
	coordinate_crs VARCHAR(16) NOT NULL, 
	PRIMARY KEY (spot_id), 
	FOREIGN KEY(spot_id) REFERENCES sea_spot_profiles (spot_id), 
	FOREIGN KEY(source_id) REFERENCES spot_sources (id)
)""")
    op.execute("""CREATE TABLE spot_public_positions (
	spot_id INTEGER NOT NULL, 
	source_id INTEGER NOT NULL, 
	reviewer_id INTEGER NOT NULL, 
	accuracy VARCHAR(20) NOT NULL, 
	latitude NUMERIC(10, 6) NOT NULL, 
	longitude NUMERIC(10, 6) NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (spot_id), 
	FOREIGN KEY(spot_id) REFERENCES fishing_spots (id), 
	FOREIGN KEY(source_id) REFERENCES spot_sources (id), 
	FOREIGN KEY(reviewer_id) REFERENCES users (id)
)""")
    op.execute("""CREATE TABLE spot_salinity_observations (
	id SERIAL NOT NULL, 
	spot_id INTEGER NOT NULL, 
	source_id INTEGER NOT NULL, 
	salinity_value NUMERIC(10, 4) NOT NULL, 
	salinity_unit VARCHAR(20) NOT NULL, 
	salinity_observed_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (salinity_value >= 0), 
	FOREIGN KEY(spot_id) REFERENCES fishing_spots (id), 
	FOREIGN KEY(source_id) REFERENCES spot_sources (id)
)""")
    op.execute('CREATE INDEX ix_spot_salinity_observations_spot_id ON spot_salinity_observations (spot_id)')
    op.execute("""CREATE TABLE spot_verifications (
	id SERIAL NOT NULL, 
	spot_id INTEGER NOT NULL, 
	source_id INTEGER NOT NULL, 
	reviewer_id INTEGER NOT NULL, 
	subject VARCHAR(40) NOT NULL, 
	result VARCHAR(30) NOT NULL, 
	notes TEXT NOT NULL, 
	verified_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(spot_id) REFERENCES fishing_spots (id), 
	FOREIGN KEY(source_id) REFERENCES spot_sources (id), 
	FOREIGN KEY(reviewer_id) REFERENCES users (id)
)""")
    op.execute('CREATE INDEX ix_spot_verifications_spot_id ON spot_verifications (spot_id)')
    op.execute("""CREATE TABLE charter_service_rates (
	id SERIAL NOT NULL, 
	service_id INTEGER NOT NULL, 
	kind VARCHAR(16) NOT NULL, 
	currency VARCHAR(3) NOT NULL, 
	unit VARCHAR(24) NOT NULL, 
	amount NUMERIC(12, 2) NOT NULL, 
	starts_on DATE NOT NULL, 
	ends_on DATE NOT NULL, 
	source VARCHAR(500) NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (amount >= 0 AND ends_on >= starts_on), 
	FOREIGN KEY(service_id) REFERENCES charter_services (id)
)""")
    op.execute('CREATE INDEX ix_charter_service_rates_service_id ON charter_service_rates (service_id)')
    op.execute("""CREATE TABLE spot_service_relations (
	service_id INTEGER NOT NULL, 
	spot_id INTEGER NOT NULL, 
	PRIMARY KEY (service_id, spot_id), 
	FOREIGN KEY(service_id) REFERENCES charter_services (id), 
	FOREIGN KEY(spot_id) REFERENCES sea_spot_profiles (spot_id)
)""")
    op.execute('CREATE INDEX ix_spot_service_relations_spot_id ON spot_service_relations (spot_id)')

    op.execute("""
        CREATE FUNCTION guard_spot_removal() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Archive fishing spots instead of removing them' USING ERRCODE='23503';
        END $$""")
    op.execute("CREATE TRIGGER prevent_spot_removal BEFORE DELETE OR TRUNCATE ON fishing_spots "
               "FOR EACH STATEMENT EXECUTE FUNCTION guard_spot_removal()")
    op.execute("""
        CREATE FUNCTION guard_catch_spot() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE target_status text;
        BEGIN
            IF TG_OP = 'UPDATE' AND NEW.spot_id = OLD.spot_id THEN RETURN NEW; END IF;
            SELECT publish_status INTO target_status FROM fishing_spots WHERE id = NEW.spot_id FOR UPDATE;
            IF target_status = 'archived' THEN
                RAISE EXCEPTION 'Cannot attach catch to archived spot' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END $$""")
    op.execute("CREATE TRIGGER protect_catch_spot BEFORE INSERT OR UPDATE OF spot_id ON catch_logs "
               "FOR EACH ROW EXECUTE FUNCTION guard_catch_spot()")


def downgrade():
    conn = op.get_bind()
    op.execute("SET LOCAL lock_timeout = '3s'")
    tables = ('spot_service_relations', 'charter_service_rates', 'spot_verifications', 'spot_salinity_observations', 'spot_public_positions', 'spot_private_positions', 'sea_spot_types', 'sea_spot_species', 'sea_spot_months', 'sea_spot_methods', 'charter_services', 'catch_publications', 'spot_sources', 'sea_spot_profiles', 'fishing_boats', 'spot_media_assets', 'sea_area_regions', 'fish_species_aliases', 'boat_operators', 'sea_regions', 'sea_areas')
    # Keep the emptiness checks and all DDL under the same table locks.
    for table in ("fishing_spots", *tables):
        op.execute(f'LOCK TABLE "{table}" IN ACCESS EXCLUSIVE MODE')
    for table in tables:
        if conn.execute(sa.text(f'SELECT EXISTS (SELECT FROM "{table}")')).scalar_one():
            raise RuntimeError("Sea records exist. Retain schema and roll back feature flags.")
    if conn.execute(sa.text("SELECT EXISTS (SELECT FROM fishing_spots WHERE water_environment IS NOT NULL "
                            "OR publish_status='archived')")).scalar_one():
        raise RuntimeError("Classification or archived spots exist. Retain archive and privacy protections.")
    op.execute("DROP TRIGGER protect_catch_spot ON catch_logs")
    op.execute("DROP FUNCTION guard_catch_spot()")
    op.execute("DROP TRIGGER prevent_spot_removal ON fishing_spots")
    op.execute("DROP FUNCTION guard_spot_removal()")
    for table in tables:
        op.drop_table(table)
    op.drop_index("ix_catch_spot_date_id", table_name="catch_logs")
    op.drop_constraint("ck_spot_environment", "fishing_spots", type_="check")
    op.drop_column("fishing_spots", "water_environment")
