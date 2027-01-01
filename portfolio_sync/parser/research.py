from pathlib import Path
import yaml
import json
import jsonschema
from typing import Dict, Any, List

class ResearchParser:
    def __init__(self, research_dir: Path = Path("research"), schema_path: Path = Path("schemas/research.json")):
        self.research_dir = research_dir
        self.schema_path = schema_path
        with open(self.schema_path, "r", encoding="utf-8") as f:
            self.schema = json.load(f)

    def parse_file(self, file_path: Path) -> Dict[str, Any]:
        content = file_path.read_text(encoding="utf-8")
        parts = content.split("---", 2)
        if len(parts) < 3:
            raise ValueError(f"Invalid frontmatter format in {file_path}")
        
        frontmatter = yaml.safe_load(parts[1])
        body = parts[2].strip()

        # Validate against schema
        jsonschema.validate(instance=frontmatter, schema=self.schema)

        return {
            "slug": file_path.stem,
            "frontmatter": frontmatter,
            "body": body,
            "path": str(file_path)
        }

    def parse_all(self) -> List[Dict[str, Any]]:
        if not self.research_dir.exists():
            return []
        papers = []
        for file_path in sorted(self.research_dir.glob("*.md")):
            papers.append(self.parse_file(file_path))
        return papers
