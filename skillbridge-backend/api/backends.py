from django.contrib.auth.backends import ModelBackend
from .models import User

class EmailBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, *, lock_account=False, **kwargs):
        accounts = User.objects.select_for_update() if lock_account else User.objects
        try:
            user = accounts.get(email__iexact=username)
        except User.DoesNotExist:
            # Match Django's dummy-hash behavior for unknown identities.
            User().set_password(password)
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
