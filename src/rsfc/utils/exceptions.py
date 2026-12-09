class RSFCError(Exception):
    """Base class for RSFC errors that are shown to the user without a traceback."""
    pass


class GithubRateLimitExceeded(RSFCError):
    pass


class RepositoryNotFoundError(RSFCError):
    """The repository does not exist or is not accessible with the given credentials."""
    pass