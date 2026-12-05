"""在模型导入时写入表注释和字段注释，供迁移同步到 MySQL COMMENT。"""


def apply_comments(model, table_comment, columns):
    model._meta.db_table_comment = table_comment
    model._meta.original_attrs["db_table_comment"] = table_comment
    for name, comment in columns.items():
        model._meta.get_field(name).db_comment = comment
