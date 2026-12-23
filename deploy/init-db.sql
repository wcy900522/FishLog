\getenv app_password FISHLOG_DB_PASSWORD
CREATE ROLE fishlog_app LOGIN PASSWORD :'app_password';
ALTER DATABASE fishlog OWNER TO fishlog_app;
REVOKE CONNECT ON DATABASE fishlog FROM PUBLIC;
