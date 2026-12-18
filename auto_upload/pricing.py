"""Preview VND prices using the standard wholesale amount in the catalogue."""
from decimal import Decimal, ROUND_CEILING


def calculate_prices(products, markup, step):
    result = {}
    unavailable = []
    for product in products:
        sku = product["Mã sản phẩm"]
        base = product.get("Giá quy đổi (VND)", {}).get("Đơn giá sỉ")
        if type(base) is not int or base <= 0:
            unavailable.append(sku)
            continue
        units = (Decimal(base) * (1 + Decimal(str(markup)) / 100) / step)
        result[sku] = int(units.to_integral_value(rounding=ROUND_CEILING)) * step
    return result, unavailable
