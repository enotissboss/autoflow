from allautimize.application.repositories.repository import Repository


class BaseRepository(Repository):
    """Base repository class.

    This class automatically wraps all public asynchronous methods.
    """
