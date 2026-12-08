from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("workspace", "0001_initial")]
    operations = [
        migrations.CreateModel(
            name="ApplicationVersion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("generation", models.UUIDField(editable=False)),
                ("revision", models.PositiveBigIntegerField()),
                ("payload", models.JSONField()),
                ("archived_at", models.DateTimeField()),
                (
                    "application",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE, related_name="versions", to="workspace.application"
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("application", "generation", "revision"), name="oq_version_unique"),
                    models.CheckConstraint(
                        condition=models.Q(revision__gte=1, revision__lte=9007199254740991),
                        name="oq_version_revision_bound",
                    ),
                ]
            },
        ),
        migrations.RunSQL(
            """
            ALTER TABLE workspace_applicationversion ENABLE ROW LEVEL SECURITY;
            ALTER TABLE workspace_applicationversion FORCE ROW LEVEL SECURITY;
            CREATE POLICY oq_version_owner ON workspace_applicationversion
              USING (EXISTS (SELECT 1 FROM workspace_application a
                WHERE a.id = workspace_applicationversion.application_id AND a.generation = workspace_applicationversion.generation
                AND a.owner_id::text = current_setting('orqevia.owner_id', true)))
              WITH CHECK (EXISTS (SELECT 1 FROM workspace_application a
                WHERE a.id = workspace_applicationversion.application_id AND a.generation = workspace_applicationversion.generation
                AND a.owner_id::text = current_setting('orqevia.owner_id', true)));
            CREATE FUNCTION oq_archive_application() RETURNS trigger
              LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, public AS $$
            BEGIN
              IF NEW.id IS DISTINCT FROM OLD.id OR NEW.owner_id IS DISTINCT FROM OLD.owner_id
                 OR NEW.application_id IS DISTINCT FROM OLD.application_id
                 OR NEW.generation IS DISTINCT FROM OLD.generation
                 OR NEW.revision <> OLD.revision + 1 THEN
                RAISE EXCEPTION 'Invalid application revision transition' USING ERRCODE = '23514';
              END IF;
              INSERT INTO public.workspace_applicationversion
                (application_id, generation, revision, payload, archived_at)
                VALUES (OLD.id, OLD.generation, OLD.revision, OLD.payload, statement_timestamp());
              DELETE FROM public.workspace_applicationversion
                WHERE application_id = OLD.id AND generation = OLD.generation
                  AND revision < NEW.revision - 20;
              RETURN NEW;
            END;
            $$;
            CREATE TRIGGER oq_application_archive BEFORE UPDATE ON workspace_application
              FOR EACH ROW EXECUTE FUNCTION oq_archive_application();
            """,
            """
            DROP TRIGGER oq_application_archive ON workspace_application;
            DROP FUNCTION oq_archive_application();
            DROP POLICY oq_version_owner ON workspace_applicationversion;
            ALTER TABLE workspace_applicationversion NO FORCE ROW LEVEL SECURITY;
            ALTER TABLE workspace_applicationversion DISABLE ROW LEVEL SECURITY;
            """,
        ),
    ]
