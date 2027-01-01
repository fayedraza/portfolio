from typing import Dict, Any

class ResearchMapper:
    @staticmethod
    def map_to_notion_properties(frontmatter: Dict[str, Any]) -> Dict[str, Any]:
        properties = {
            "Title": {
                "title": [
                    {
                        "text": {
                            "content": frontmatter.get("title", "")
                        }
                    }
                ]
            },
            "Date": {
                "date": {
                    "start": frontmatter.get("date")
                }
            },
            "Hyperlink": {
                "url": frontmatter.get("hyperlink")
            }
        }

        if "venue" in frontmatter and frontmatter["venue"]:
            properties["Venue"] = {
                "rich_text": [
                    {
                        "text": {
                            "content": frontmatter["venue"]
                        }
                    }
                ]
            }

        if "abstract" in frontmatter and frontmatter["abstract"]:
            properties["Abstract"] = {
                "rich_text": [
                    {
                        "text": {
                            "content": frontmatter["abstract"]
                        }
                    }
                ]
            }

        if "tags" in frontmatter and frontmatter["tags"]:
            properties["Tags"] = {
                "multi_select": [{"name": tag} for tag in frontmatter["tags"]]
            }

        return properties
