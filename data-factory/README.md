# ML Data Factory — R1 foundation
Status: IMPLEMENTED MIGRATION CANDIDATE / RUNTIME QUALIFICATION OPEN.
This is the seven-entity foundation, not a complete Data Factory, not a LIVE Desktop server.
See [the physical model](../docs/specs/data-factory-foundation-r1.md).
Java 21, Spring Boot 4.1.3, Maven. Liquibase alone owns schema creation.
No JPA until the migration gate passes; no REST, UI or authentication endpoints.
DEV (H2 in-memory, no external services):
```sh
mvn -f data-factory/pom.xml clean test
mvn -f data-factory/pom.xml spring-boot:run -Dspring-boot.run.profiles=dev
```
At this non-web stage the application exits after migration; the dev database is ephemeral.
PostgreSQL qualification (dedicated EMPTY disposable database only):
```sh
export DF_DB_URL=jdbc:postgresql://localhost:5432/mlf_test
export DF_DB_USER=mlf
export DF_DB_PASSWORD='<local test password>'
mvn -f data-factory/pom.xml clean test -Ddf.test.profile=prod
```
Never run the qualification test against production or a shared database.
No default production credentials, demo users, tenant tables or previous candidate DDL.
