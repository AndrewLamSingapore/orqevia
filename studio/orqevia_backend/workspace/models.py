import uuid
from django.conf import settings
from django.db import models


class Application(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    application_id = models.CharField(max_length=80)
    generation = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    revision = models.PositiveBigIntegerField(default=1)
    payload = models.JSONField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "application_id"], name="oq_owner_application_unique"),
            models.CheckConstraint(
                condition=models.Q(revision__gte=1, revision__lte=9007199254740991), name="oq_revision_bound"
            ),
        ]


class ApplicationVersion(models.Model):
    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="versions")
    generation = models.UUIDField(editable=False)
    revision = models.PositiveBigIntegerField()
    payload = models.JSONField()
    archived_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["application", "generation", "revision"], name="oq_version_unique"),
            models.CheckConstraint(
                condition=models.Q(revision__gte=1, revision__lte=9007199254740991), name="oq_version_revision_bound"
            ),
        ]
