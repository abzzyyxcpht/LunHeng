"""Normalize generated numbers before browser-bound record hashes are made.

Browsers serialize both Python 1 and 1.0 as 1. Historical input digests and
uploaded author material are not rewritten. Boolean values stay booleans.
"""
def transport_numbers(value):
    if type(value) is float and value.is_integer():
        return int(value)
    if isinstance(value,list):
        return [transport_numbers(item) for item in value]
    if isinstance(value,dict):
        return {key:transport_numbers(item) for key,item in value.items()}
    return value
