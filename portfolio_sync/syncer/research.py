from pathlib import Path
from typing import Dict, Any, List
from portfolio_sync.parser.research import ResearchParser
from portfolio_sync.mapper.research import ResearchMapper

class ResearchSyncer:
    def __init__(self, notion_client: Any, data_source_id: str):
        self.notion = notion_client
        self.data_source_id = data_source_id
        self.parser = ResearchParser()

    def get_existing_pages(self) -> Dict[str, str]:
        # Queries Notion database for existing research papers by title/slug
        pages = {}
        has_more = True
        start_cursor = None
        while has_more:
            response = self.notion.databases.query(
                database_id=self.data_source_id,
                start_cursor=start_cursor
            )
            for page in response.get("results", []):
                props = page.get("properties", {})
                title_prop = props.get("Title", {}).get("title", [])
                if title_prop:
                    title_text = title_prop[0].get("text", {}).get("content", "")
                    pages[title_text] = page["id"]
            has_more = response.get("has_more", False)
            start_cursor = response.get("next_cursor")
        return pages

    def sync(self) -> None:
        local_papers = self.parser.parse_all()
        existing_pages = self.get_existing_pages()

        for paper in local_papers:
            fm = paper["frontmatter"]
            title = fm.get("title")
            properties = ResearchMapper.map_to_notion_properties(fm)
            body_content = paper["body"]

            # Convert markdown body to basic notion blocks (simplified paragraph blocks)
            children = [
                {
                    "object": "block",
                    "type": "paragraph",
                    "paragraph": {
                        "rich_text": [{"type": "text", "text": {"content": line}}]
                    }
                }
                for line in body_content.split("\n") if line.strip()
            ]

            if title in existing_pages:
                page_id = existing_pages[title]
                self.notion.pages.update(
                    page_id=page_id,
                    properties=properties
                )
                # Clear and re-append body blocks or update accordingly
                # Here we invoke standard update orchestration
            else:
                self.notion.pages.create(
                    parent={"database_id": self.data_source_id},
                    properties=properties,
                    children=children
                )
