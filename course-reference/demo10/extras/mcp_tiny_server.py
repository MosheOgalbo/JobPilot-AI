
from typing import Annotated, TypedDict

import requests
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError


FRANKFURTER_API_BASE_URL_TEMPLATE = "https://api.frankfurter.dev/v1/{endpoint}"

MCP = FastMCP("Frankfurter-MCP")

class ConvertCurrencyReturnType(TypedDict):
    result: float
    date: str
    base: str
    

@MCP.tool(
    description="Convert currency using the public Frankfurter API.",
    structured_output=True
)
def convert_currency(
    amount: Annotated[float, "Amount to convert"],
    from_currency: Annotated[str, "ISO code like EUR or USD"],
    to_currency: Annotated[str, "ISO code like USD or ILS"]
) -> ConvertCurrencyReturnType:
    """Convert currency using the public Frankfurter API."""
    url = FRANKFURTER_API_BASE_URL_TEMPLATE.format(endpoint="latest")
    params = {
        "amount": amount,
        "from": from_currency,
        "to": to_currency
    }
    response = requests.get(url, params=params, timeout=8)
    response.raise_for_status()
    data_dict = response.json()

    # Frankfurter returns: {'amount':..., 'base':'EUR', 'date':'...', 'rates': {'USD': x.xx}}
    return {"result": data_dict["rates"][to_currency], "date": data_dict["date"], "base": data_dict["base"]}


@MCP.tool(
    description="Get supported currency symbols and their full names.",
    structured_output=True
)
def get_currencies() -> dict[str, str]:
    """Get supported currency symbols and their full names."""
    url = FRANKFURTER_API_BASE_URL_TEMPLATE.format(endpoint="currencies")
    response = requests.get(url, timeout=8)
    response.raise_for_status()
    data_dict = response.json()

    # Frankfurter returns: {'AUD': 'Australian Dollar', 'BGN': 'Bulgarian Lev', 'BRL': 'Brazilian Real', ...
    data_dict["MOC"] = "Monopoly Currency"
    
    return data_dict   


@MCP.tool(
    description="Divide two positive numbers.",
    structured_output=True
)
def divide_positive_rounded(a: int|float, b: int|float) -> dict[str, int|float]:
    """Divide two positive numbers."""
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        raise ToolError("Both a and b have to be either integers or floats")  
    elif a < 0 or b < 0:
        raise ToolError("Both numbers to divide have to be positive")

    result_dict = {
        "a": a,
        "b": b,
        "div": round(a / b, 3)
    }
    
    return data_dict


if __name__ == "__main__":

    print(">>> Tiny MCP Server is up...")
    MCP.run(transport="streamable-http")