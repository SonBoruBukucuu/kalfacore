from .pricing import subtotal


def checkout(price, quantity):
    return subtotal(price, quantity)
