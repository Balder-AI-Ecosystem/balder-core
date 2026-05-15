import re

def detect_workflow_chain(message: str) -> list[str]:
    """
    Splits a message into multiple actionable steps if it contains sequential keywords.
    E.g., "mở email của tôi xem có email mới nào ko" -> ["mở email của tôi", "xem có email mới nào ko"]
    """
    normalized = message.strip()
    # List of splitters. Note: order matters (longer first)
    splitters = [
        r"\brồi\b",
        r"\bsau đó\b",
        r"\bxong thì\b",
        r"\bxong rồi\b",
        r"\bxem có\b",
        r"\bđể xem\b",
        r"\bđể\b",
        r"\bvà\b"
    ]
    
    # We don't want to split if the resulting part is too short or not an action.
    # Let's just use a simple regex split for now.
    pattern = r"(?i)\s+(" + "|".join(splitters) + r")\s+"
    parts = re.split(pattern, normalized)
    
    steps = []
    current_step = ""
    
    for i in range(len(parts)):
        if i % 2 == 0:
            part = parts[i].strip()
            if part:
                current_step += part
                steps.append(current_step.strip())
                current_step = ""
        else:
            # It's a splitter. 
            splitter = parts[i].strip().lower()
            if splitter in ("xem có", "để xem", "xem"):
                # "xem có" -> "xem có" should be kept as part of the NEXT step's verb
                current_step = splitter + " "
            else:
                pass # Just split

    if current_step and current_step.strip() not in ("xem có", "để xem", "xem"):
        steps.append(current_step.strip())
        
    # If there's only one step, or the split parts are too small, return empty to indicate no chain.
    if len(steps) <= 1:
        return []
        
    # Heuristic: A valid step usually has at least 2 words or a known verb
    valid_steps = [s for s in steps if len(s.split()) >= 2 or s.lower() in ("xem", "đọc", "mở", "check")]
    if len(valid_steps) > 1:
        return valid_steps
    
    return []
