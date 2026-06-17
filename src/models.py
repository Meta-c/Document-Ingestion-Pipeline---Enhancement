from dataclasses import dataclass
from typing import Optional, Dict, Any

@dataclass
class DocumentChunk:
    """Standardized document chunk format for inter-module communication."""
    filename: str
    title: str
    content: str
    location: str
    metadata: Optional[Dict[str, Any]] = None
