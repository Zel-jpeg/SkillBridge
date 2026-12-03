"""Recheck account access on every JWT request, not only when minting tokens."""
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from .account_credentials import account_can_sign_in


class AccountJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if not account_can_sign_in(user):
            raise AuthenticationFailed('Account access has changed. Please sign in again.', code='account_access_changed')
        return user
