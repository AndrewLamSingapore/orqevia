import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True
    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(
            name="Application",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("application_id", models.CharField(max_length=80)),
                ("generation", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("revision", models.PositiveBigIntegerField(default=1)),
                ("payload", models.JSONField()),
                ("owner", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("owner", "application_id"), name="oq_owner_application_unique"),
                    models.CheckConstraint(
                        condition=models.Q(revision__gte=1, revision__lte=9007199254740991), name="oq_revision_bound"
                    ),
                ]
            },
        ),
        migrations.RunSQL(
            """ALTER TABLE workspace_application ENABLE ROW LEVEL SECURITY;
               ALTER TABLE workspace_application FORCE ROW LEVEL SECURITY;
               CREATE POLICY oq_owner_isolation ON workspace_application
               USING (owner_id::text = current_setting('orqevia.owner_id', true))
               WITH CHECK (owner_id::text = current_setting('orqevia.owner_id', true));""",
            """DROP POLICY oq_owner_isolation ON workspace_application;
               ALTER TABLE workspace_application NO FORCE ROW LEVEL SECURITY;
               ALTER TABLE workspace_application DISABLE ROW LEVEL SECURITY;""",
        ),
    ]
