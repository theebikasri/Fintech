"""
FinGuard Deterministic Financial Calculation Utilities
Performs exact mathematical calculations and Indian Rupee (INR/₹) formatting.
"""

def format_inr(number):
    """
    Format a number into Indian Rupee format (e.g. 125000 -> "1,25,000", 1850 -> "1,850").
    Strictly handles INR values only.
    """
    if number is None:
        return "0"
    try:
        val = int(round(float(number)))
    except (ValueError, TypeError):
        return str(number)
    
    sign = "-" if val < 0 else ""
    val = abs(val)
    s = str(val)
    
    if len(s) <= 3:
        return f"{sign}{s}"
    
    last3 = s[-3:]
    rest = s[:-3]
    
    res = []
    while len(rest) > 2:
        res.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        res.append(rest)
    
    res.reverse()
    return f"{sign}{','.join(res)},{last3}"


def calculate_monthly_total(subscriptions):
    """
    Sums the monthly amounts for all recurring subscriptions.
    Normalizes annual/quarterly frequency to monthly equivalent if needed.
    """
    total = 0.0
    for sub in subscriptions:
        amount = sub.get("amount", 0)
        frequency = str(sub.get("frequency", "monthly")).lower()
        
        try:
            amt = float(amount)
        except (ValueError, TypeError):
            amt = 0.0
            
        if "year" in frequency or "annual" in frequency:
            total += amt / 12.0
        elif "quarter" in frequency:
            total += amt / 3.0
        elif "week" in frequency:
            total += amt * 4.33
        else:
            total += amt
            
    return round(total, 2)


def process_bill_changes(bill_changes):
    """
    Performs deterministic calculations for bill changes:
    - Absolute difference (current - previous)
    - Percentage change ((diff / previous) * 100)
    - Formatted strings with INR sign ₹
    """
    processed = []
    for change in bill_changes:
        name = change.get("name", "Bill")
        prev = float(change.get("previous_amount", 0) or 0)
        curr = float(change.get("current_amount", 0) or 0)
        
        diff = curr - prev
        pct = ((diff / prev) * 100.0) if prev > 0 else 0.0
        
        is_increase = diff > 0
        diff_formatted = f"{'+' if is_increase else ''}₹{format_inr(diff)}"
        pct_formatted = f"{'+' if is_increase else ''}{round(pct, 2)}%"
        
        processed.append({
            "name": name,
            "previous_amount": prev,
            "current_amount": curr,
            "previous_formatted": f"₹{format_inr(prev)}",
            "current_formatted": f"₹{format_inr(curr)}",
            "difference": diff,
            "difference_formatted": diff_formatted,
            "percentage": round(pct, 2),
            "percentage_formatted": pct_formatted,
            "status": "Increase" if is_increase else ("Decrease" if diff < 0 else "Unchanged"),
            "flag": "Worth checking" if is_increase and pct >= 5 else "Normal"
        })
        
    return processed
