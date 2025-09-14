# -*- coding: utf-8 -*-
"""
    exceptions.py

    Exceptions raised by the Kite Connect client.

    :copyright: (c) 2021 by Zerodha Technology.
    :license: see LICENSE for details.
"""


class KiteException(Exception):
    """
    Base exception class for the Kite Connect client.

    Every specific Kite Connect client exception is a subclass of this class.
    It provides a unified interface for handling all client-related errors.

    Attributes:
        message (str): A description of the error.
        code (int): An HTTP status code that represents the error.
    """

    def __init__(self, message, code=500):
        """
        Initializes the KiteException.

        Args:
            message (str): A description of the error.
            code (int, optional): An HTTP status code. Defaults to 500.
        """
        super(KiteException, self).__init__(message)
        self.code = code


class GeneralException(KiteException):
    """
    An unclassified, general error.

    This exception is raised for errors that do not fall into any specific category.

    Attributes:
        message (str): A description of the error.
        code (int): The HTTP status code, which defaults to 500.
    """

    def __init__(self, message, code=500):
        """
        Initializes the GeneralException.

        Args:
            message (str): A description of the error.
            code (int, optional): An HTTP status code. Defaults to 500.
        """
        super(GeneralException, self).__init__(message, code)


class TokenException(KiteException):
    """
    Represents all token and authentication-related errors.

    This exception is raised when there are issues with authentication,
    such as an invalid or expired access token.

    Attributes:
        message (str): A description of the error.
        code (int): The HTTP status code, which defaults to 403.
    """

    def __init__(self, message, code=403):
        """
        Initializes the TokenException.

        Args:
            message (str): A description of the error.
            code (int, optional): An HTTP status code. Defaults to 403.
        """
        super(TokenException, self).__init__(message, code)


class PermissionException(KiteException):
    """
    Represents permission-denied exceptions for certain API calls.

    This exception is raised when the user does not have the necessary
    permissions to perform a requested action.

    Attributes:
        message (str): A description of the error.
        code (int): The HTTP status code, which defaults to 403.
    """

    def __init__(self, message, code=403):
        """
        Initializes the PermissionException.

        Args:
            message (str): A description of the error.
            code (int, optional): An HTTP status code. Defaults to 403.
        """
        super(PermissionException, self).__init__(message, code)


class OrderException(KiteException):
    """
    Represents all order placement and manipulation errors.

    This exception is raised for any issues related to placing, modifying,
    or canceling orders.

    Attributes:
        message (str): A description of the error.
        code (int): The HTTP status code, which defaults to 500.
    """

    def __init__(self, message, code=500):
        """
        Initializes the OrderException.

        Args:
            message (str): A description of the error.
            code (int, optional): An HTTP status code. Defaults to 500.
        """
        super(OrderException, self).__init__(message, code)


class InputException(KiteException):
    """
    Represents user input errors such as missing or invalid parameters.

    This exception is raised when the input provided by the user is incorrect
    or missing.

    Attributes:
        message (str): A description of the error.
        code (int): The HTTP status code, which defaults to 400.
    """

    def __init__(self, message, code=400):
        """
        Initializes the InputException.

        Args:
            message (str): A description of the error.
            code (int, optional): An HTTP status code. Defaults to 400.
        """
        super(InputException, self).__init__(message, code)


class DataException(KiteException):
    """
    Represents a bad response from the backend Order Management System (OMS).

    This exception is raised when the server returns a response that the client
    cannot parse or understand.

    Attributes:
        message (str): A description of the error.
        code (int): The HTTP status code, which defaults to 502.
    """



    def __init__(self, message, code=502):
        """
        Initializes the DataException.

        Args:
            message (str): A description of the error.
            code (int, optional): An HTTP status code. Defaults to 502.
        """
        super(DataException, self).__init__(message, code)


class NetworkException(KiteException):
    """
    Represents a network issue between Kite and the backend OMS.

    This exception is raised when there is a network-level error, such as a
    timeout or a connection problem.

    Attributes:
        message (str): A description of the error.
        code (int): The HTTP status code, which defaults to 503.
    """

    def __init__(self, message, code=503):
        """
        Initializes the NetworkException.

        Args:
            message (str): A description of the error.
            code (int, optional): An HTTP status code. Defaults to 503.
        """
        super(NetworkException, self).__init__(message, code)
