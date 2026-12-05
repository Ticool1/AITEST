from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('interface', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='interfacetestconversation',
            name='purpose',
            field=models.CharField(
                db_comment='对话目的：functional 功能测试，interface 接口测试，performance 性能测试，other 其他',
                default='interface',
                max_length=16,
                verbose_name='对话目的',
            ),
        ),
    ]
