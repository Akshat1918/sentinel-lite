from .bootstrap import migrate, seed_demo


def bootstrap():
    migrate()
    return seed_demo()
