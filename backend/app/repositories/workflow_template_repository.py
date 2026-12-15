"""工作流模板仓储。"""


class WorkflowTemplateVersionExists(Exception):
    """同一模板 ID 与版本的记录已存在。"""


class WorkflowTemplateRepository:
    """API 设备画布保存的工作流模板仓储，记录按模板 ID 加版本唯一。"""

    COLLECTION = "workflow_templates"

    def __init__(self, database) -> None:
        """初始化仓储。

        Args:
            database: MongoDB 数据库实例。
        """
        self._templates = database[self.COLLECTION]
        self._templates.create_index(
            [("template_id", 1), ("template_version", 1)],
            unique=True,
        )

    def insert(self, record: dict) -> dict:
        """写入一条模板记录。

        Args:
            record: 模板记录。

        Returns:
            入库后的模板记录。

        Raises:
            WorkflowTemplateVersionExists: 同一模板 ID 加版本已存在。
        """
        if self.get(record["template_id"], record["template_version"]) is not None:
            raise WorkflowTemplateVersionExists(
                f"{record['template_id']}@{record['template_version']} 已存在"
            )
        self._templates.insert_one(dict(record))
        return dict(record)

    def update(self, record: dict) -> dict | None:
        """原地覆盖同版本的模板记录，保留首次发布人与发布时间。

        Args:
            record: 模板记录，按模板 ID 加版本定位已存在的记录。

        Returns:
            覆盖后的模板记录；记录不存在时为 None。
        """
        query = {
            "template_id": record["template_id"],
            "template_version": record["template_version"],
        }
        updates = {
            key: value
            for key, value in record.items()
            if key not in ("published_at", "published_by")
        }
        result = self._templates.update_one(query, {"$set": updates})
        if result.matched_count == 0:
            return None
        return self.get(query["template_id"], query["template_version"])

    def get(self, template_id: str, template_version: str) -> dict | None:
        """读取指定模板版本。

        Args:
            template_id: 模板 ID。
            template_version: 模板版本。

        Returns:
            模板记录；不存在时为 None。
        """
        return self._strip(
            self._templates.find_one(
                {
                    "template_id": template_id,
                    "template_version": template_version,
                }
            )
        )

    def list(self, keyword: str | None = None, device_key: str | None = None) -> list[dict]:
        """按发布时间倒序查询模板。

        Args:
            keyword: 模糊匹配模板 ID、版本与名称。
            device_key: 按目标设备过滤。

        Returns:
            模板记录列表。
        """
        query: dict = {}
        if device_key:
            query["device_key"] = device_key
        records = [
            self._strip(item)
            for item in self._templates.find(query).sort("published_at", -1)
        ]
        if keyword:
            needle = keyword.lower()
            records = [
                item
                for item in records
                if needle
                in " ".join(
                    str(item.get(field) or "")
                    for field in ("template_id", "template_version", "name")
                ).lower()
            ]
        return records

    def delete(self, template_id: str, template_version: str) -> bool:
        """删除指定模板版本。

        Args:
            template_id: 模板 ID。
            template_version: 模板版本。

        Returns:
            是否删除了记录。
        """
        result = self._templates.delete_one(
            {
                "template_id": template_id,
                "template_version": template_version,
            }
        )
        return result.deleted_count > 0

    @staticmethod
    def _strip(document: dict | None) -> dict | None:
        """去掉 Mongo 的内部主键。

        Args:
            document: Mongo 文档。

        Returns:
            不带 _id 的字典；入参为 None 时返回 None。
        """
        if document is None:
            return None
        item = dict(document)
        item.pop("_id", None)
        return item
