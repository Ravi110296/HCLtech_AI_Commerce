"""Custom exceptions for SecureShield AI modules."""


class SecureShieldAIError(Exception):
    """Base exception for SecureShield AI modules."""


class DependencyNotConfiguredError(SecureShieldAIError):
    """Raised when an external team-owned service or repository is not wired."""


class ValidationError(SecureShieldAIError):
    """Raised when AI inputs or outputs fail validation."""


class LLMUnavailableError(SecureShieldAIError):
    """Raised when the configured LLM provider is unavailable or returns invalid output."""


class RetrievalUnavailableError(SecureShieldAIError):
    """Raised when the embedding service or vector repository is unavailable."""


class AccessControlError(SecureShieldAIError):
    """Raised when a user attempts to access unauthorized policies or staff documents."""
