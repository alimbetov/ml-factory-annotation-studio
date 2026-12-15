package io.mlfactory.datafactory;

import java.sql.Connection;
import java.sql.SQLException;
import java.util.HashSet;
import java.util.Set;
import java.util.UUID;
import javax.sql.DataSource;
import org.junit.jupiter.api.Test;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.context.ConfigurableApplicationContext;
import static org.junit.jupiter.api.Assertions.*;

class FoundationMigrationTest {
    private static final String PROFILE = System.getProperty("df.test.profile", "dev");
    private static final Set<String> TABLES = Set.of("iam_user", "iam_role", "project", "project_member",
            "taxonomy_version", "taxonomy_category", "taxonomy_attribute", "databasechangelog", "databasechangeloglock");

    @Test
    void freshMigrationConstraintsAndSecondStartup() throws Exception {
        assertTrue(Set.of("dev", "prod").contains(PROFILE));
        if ("prod".equals(PROFILE)) {
            assertTrue(System.getenv("DF_DB_URL").endsWith("/mlf_test"),
                    "PostgreSQL qualification requires a dedicated mlf_test database");
            try (Connection c = java.sql.DriverManager.getConnection(System.getenv("DF_DB_URL"),
                    System.getenv("DF_DB_USER"), System.getenv("DF_DB_PASSWORD"))) {
                assertEquals(0, scalar(c, "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'"),
                        "PostgreSQL database must be empty before the test");
            }
        }
        UUID user = UUID.randomUUID(), project = UUID.randomUUID(), other = UUID.randomUUID();
        UUID version = UUID.randomUUID(), otherVersion = UUID.randomUUID();
        try (var ctx = start(); var c = ctx.getBean(DataSource.class).getConnection()) {
            assertEquals("dev".equals(PROFILE) ? "H2" : "PostgreSQL", c.getMetaData().getDatabaseProductName());
            assertInventory(c);
            assertEquals(0, scalar(c,"SELECT count(*) FROM iam_user"));
            exec(c, "INSERT INTO iam_user(id,login,display_name,status) VALUES (?,?,?,?)",user,"tester","Tester","ACTIVE");
            rejected(c, "INSERT INTO iam_user(id,login,display_name,status) VALUES (?,?,?,?)",UUID.randomUUID(),"tester","Duplicate","ACTIVE");
            exec(c, "INSERT INTO project(id,code,name,status) VALUES (?,?,?,?)",project,"p1","Plants","ACTIVE");
            exec(c, "INSERT INTO project(id,code,name,status) VALUES (?,?,?,?)",other,"p2","Other","ACTIVE");
            exec(c, "INSERT INTO project_member(id,project_id,user_id,role_code,status) VALUES (?,?,?,?,?)",UUID.randomUUID(),project,user,"ANNOTATOR","ACTIVE");
            exec(c, "INSERT INTO project_member(id,project_id,user_id,role_code,status) VALUES (?,?,?,?,?)",UUID.randomUUID(),project,user,"REVIEWER","ACTIVE");
            rejected(c, "INSERT INTO project_member(id,project_id,user_id,role_code,status) VALUES (?,?,?,?,?)",UUID.randomUUID(),project,user,"REVIEWER","ACTIVE");
            rejected(c, "INSERT INTO project_member(id,project_id,user_id,role_code,status) VALUES (?,?,?,?,?)",UUID.randomUUID(),project,UUID.randomUUID(),"ANNOTATOR","ACTIVE");
            exec(c, "INSERT INTO taxonomy_version(id,project_id,taxonomy_id,version_code,display_name,status) VALUES (?,?,?,?,?,?)",version,project,"plants","1","Plants","DRAFT");
            exec(c, "INSERT INTO taxonomy_version(id,project_id,taxonomy_id,version_code,display_name,status) VALUES (?,?,?,?,?,?)",otherVersion,other,"plants","1","Other","DRAFT");
            rejected(c, "INSERT INTO taxonomy_version(id,project_id,taxonomy_id,version_code,display_name,status) VALUES (?,?,?,?,?,?)",UUID.randomUUID(),project,"plants","2","Plants","PUBLISHED");
            rejected(c, "UPDATE project SET current_taxonomy_version_id=? WHERE id=?",otherVersion,project);
            String cat = "INSERT INTO taxonomy_category(id,taxonomy_version_id,stable_category_id,category_code,category_title,parent_code,coco_id,scope,assignable,active,description) VALUES (?,?,?,?,?,?,?,?,?,?,?)";
            exec(c,cat,UUID.randomUUID(),version,"root","002000000","Objects",null,null,"INSTANCE",false,true,"");
            exec(c,cat,UUID.randomUUID(),version,"damage","002002000","Повреждение","002000000",2002000L,"INSTANCE",true,true,"");
            assertEquals(1, scalar(c,"SELECT count(*) FROM taxonomy_category WHERE category_code='002002000' AND coco_id=2002000"));
            rejected(c,cat,UUID.randomUUID(),version,"duplicate","002002000","Duplicate","002000000",2002000L,"INSTANCE",true,true,"");
            rejected(c,cat,UUID.randomUUID(),version,"badcoco","002003000","Wrong COCO","002000000",99L,"INSTANCE",true,true,"");
            rejected(c,cat,UUID.randomUUID(),version,"nullcoco","002003000","Missing COCO","002000000",null,"INSTANCE",true,true,"");
            rejected(c,cat,UUID.randomUUID(),version,"badparent","002003000","Wrong parent",null,null,"MATERIAL",true,true,"");
            rejected(c,cat,UUID.randomUUID(),otherVersion,"foreign","002003000","Foreign parent","002000000",null,"MATERIAL",true,true,"");
            rejected(c,cat,UUID.randomUUID(),version,"badcode","002000001","Broken hierarchy","002000000",null,"MATERIAL",true,true,"");
            String attr = "INSERT INTO taxonomy_attribute(id,taxonomy_version_id,attribute_id,name,scope,category_ids_json,value_type,is_required,constraints_json,augmentation_policy) VALUES (?,?,?,?,?,?,?,?,?,?)";
            exec(c,attr,UUID.randomUUID(),version,"visible","Visible","INSTANCE","[\"damage\"]","BOOL",true,"{}","INHERIT");
            rejected(c,attr,UUID.randomUUID(),version,"wrong","Wrong","MATERIAL","[\"damage\"]","BOOL",true,"{}","INHERIT");
        }
        try (var ctx = start(); var c = ctx.getBean(DataSource.class).getConnection()) {
            assertInventory(c);
            assertEquals(1,scalar(c,"SELECT count(*) FROM iam_user"));
            assertEquals(2,scalar(c,"SELECT count(*) FROM project_member"));
            assertEquals(2,scalar(c,"SELECT count(*) FROM taxonomy_category"));
        }
    }

    private static ConfigurableApplicationContext start() {
        return new SpringApplicationBuilder(DataFactoryApplication.class).profiles(PROFILE).run();
    }

    private static void assertInventory(Connection c) throws SQLException {
        Set<String> names = new HashSet<>();
        try (var s=c.createStatement(); var r=s.executeQuery("SELECT lower(table_name) FROM information_schema.tables WHERE lower(table_schema)='public'")) {
            while(r.next()) names.add(r.getString(1));
        }
        assertEquals(TABLES,names);
        assertEquals(9,scalar(c,"SELECT count(*) FROM databasechangelog"));
        assertEquals(4,scalar(c,"SELECT count(*) FROM iam_role"));
    }

    private static int scalar(Connection c,String sql) throws SQLException {
        try (var s=c.createStatement(); var r=s.executeQuery(sql)) { assertTrue(r.next()); return r.getInt(1); }
    }

    private static void exec(Connection c,String sql,Object... args) throws SQLException {
        try (var s=c.prepareStatement(sql)) {
            for (int i=0;i<args.length;i++) s.setObject(i+1,args[i]);
            assertEquals(1,s.executeUpdate());
        }
    }

    private static void rejected(Connection c,String sql,Object... args) {
        SQLException e=assertThrows(SQLException.class,()->exec(c,sql,args));
        assertTrue(e.getSQLState().startsWith("23"),"Expected integrity violation, got "+e.getSQLState());
    }
}
