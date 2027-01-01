class LLMError(Exception):
    code = "llm_error"
    retryable = False


class AuthenticationError(LLMError):
    code = "authentication"


class InvalidModelError(LLMError):
    code = "invalid_model"


class RateLimitError(LLMError):
    code = "rate_limit"
    retryable = True


class LLMTimeoutError(LLMError):
    code = "timeout"
    retryable = True


class InvalidResponseError(LLMError):
    code = "invalid_response"
    retryable = True


class SchemaValidationError(LLMError):
    code = "schema_validation"
    retryable = True


class ContextLengthError(LLMError):
    code = "context_length"


class BudgetExceededError(LLMError):
    code = "budget_exceeded"
