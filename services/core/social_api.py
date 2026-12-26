"""What can go wrong when a social network is asked something. social.py decides by these what may be tried again."""


class SocialError(RuntimeError):
    """The network said no, in words that can be shown."""


class Busy(SocialError):
    """Not now. The refused call changed nothing."""


class SignInEnded(SocialError):
    """The permission was withdrawn or has ended; the person has to connect again."""


class Unsure(SocialError):
    """The connection broke after something was sent, so nobody knows yet whether it was done."""
