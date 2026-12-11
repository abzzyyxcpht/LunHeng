import hashlib
import io
import unittest
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED

from prototype.engine import review, verify_review
from prototype.ingest import ingest_document
from prototype.tables import validate_table


W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
MAIN = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml'


def word_file(body, styles='', extras=None):
    buffer = io.BytesIO()
    with ZipFile(buffer, 'w', ZIP_DEFLATED) as package:
        package.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                         f'<Override PartName="/word/document.xml" ContentType="{MAIN}"/></Types>')
        package.writestr('word/document.xml', f'<w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>')
        if styles:
            package.writestr('word/styles.xml', f'<w:styles xmlns:w="{W}">{styles}</w:styles>')
        for name, text in (extras or {}).items():
            package.writestr(name, text)
    return buffer.getvalue()


def run(text):
    return '<w:r><w:t xml:space="preserve">' + escape(text) + '</w:t></w:r>'


def para(text, style=None):
    props = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ''
    return f'<w:p>{props}{run(text)}</w:p>'


def row(values, header=False):
    props = '<w:trPr><w:tblHeader/></w:trPr>' if header else ''
    return '<w:tr>' + props + ''.join('<w:tc>' + para(v) + '</w:tc>' for v in values) + '</w:tr>'


class DocxImportTests(unittest.TestCase):
    def test_order_title_styles_table_and_document_positions(self):
        styles = ('<w:style w:styleId="PaperName" w:type="paragraph"><w:basedOn w:val="Title"/></w:style>'
                  '<w:style w:styleId="HLocal" w:type="paragraph"><w:name w:val="标题 2"/></w:style>')
        content = word_file(para('栏目') + para('Word 数值核查', 'PaperName') + '<w:p/>'
                            + para('结果', 'HLocal') + '<w:p>' + run('正文 ') + run('95.0%') + '</w:p>'
                            + para('表 7　测试集准确率', 'Caption') + '<w:tbl>' + row(['方法', '准确率'], True)
                            + row(['A | B', '94.0%']) + row(['^', '87.0%']) + '</w:tbl>' + para('10.1038/nature12373'), styles)
        result = ingest_document('核查稿.DOCX', content)
        doc = result['document']
        self.assertEqual(doc['manuscript']['title'], 'Word 数值核查')
        blocks = doc['manuscript']['paragraphs']
        self.assertEqual((blocks[2]['kind'], blocks[2]['level']), ('heading', 2))
        self.assertEqual(blocks[3]['locator'], {'kind': 'docx-paragraph', 'paragraph': 5})
        self.assertEqual(blocks[3]['text'], '正文 95.0%')
        table = next(b for b in blocks if b.get('kind') == 'table')
        self.assertEqual((table['table']['number'], table['table']['caption'], table['table']['header_rows']),
                         ('7', '测试集准确率', 1))
        self.assertEqual((table['locator']['kind'], table['locator']['table']), ('docx-table', 1))
        self.assertEqual(validate_table(table), [['方法', '准确率'], ['A | B', '94.0%'], ['^', '87.0%']])
        self.assertEqual(sum(p['text'].count('测试集准确率') for p in blocks), 1)
        self.assertEqual(doc['references'][0]['paragraph_id'], blocks[-1]['id'])
        self.assertTrue(all('page' not in b and 'page' not in b['locator'] for b in blocks))
        prov = result['provenance']
        self.assertEqual((prov['extraction_method'], prov['table_count'], prov['sha256']),
                         ('docx-body-xml', 1, hashlib.sha256(content).hexdigest()))
        self.assertNotIn('page_count', prov)
        self.assertTrue(verify_review(review(doc)))

    def test_visible_text_only_and_fields_use_cached_results(self):
        styles = '<w:style w:styleId="Off" w:type="character"><w:rPr><w:vanish/></w:rPr></w:style>'
        body = ('<w:p>' + run('A') + '<w:r><w:rPr><w:vanish/></w:rPr><w:t>private</w:t></w:r>'
                '<w:r><w:rPr><w:rStyle w:val="Off"/></w:rPr><w:t>draft</w:t></w:r>'
                '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>SEQ table</w:instrText></w:r>'
                '<w:r><w:fldChar w:fldCharType="separate"/></w:r>' + run('2') +
                '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
                '<w:hyperlink>' + run(' link') + '</w:hyperlink><w:r><w:tab/><w:t>B</w:t><w:br/><w:t>C</w:t></w:r></w:p>')
        result = ingest_document('fields.docx', word_file(body, styles, {'word/comments.xml': 'not body 10.1038/nature12373'}))
        self.assertEqual(result['document']['manuscript']['paragraphs'][0]['text'], 'A2 link\tB\nC')
        self.assertEqual(result['document']['references'], [])

    def test_revision_in_text_table_or_paragraph_mark_requires_author_decision(self):
        for tag in ['ins', 'del', 'moveFrom', 'moveTo', 'pPrChange', 'cellDel']:
            with self.subTest(tag=tag), self.assertRaisesRegex(ValueError, '修订'):
                ingest_document('draft.docx', word_file(para('稿名') + f'<w:p><w:{tag}/></w:p>'))

    def test_unsupported_table_is_disclosed_and_does_not_shift_following_table(self):
        complex_table = '<w:tbl><w:tr><w:tc><w:tcPr><w:vMerge/></w:tcPr>' + para('99%') + '</w:tc></w:tr></w:tbl>'
        result = ingest_document('tables.docx', word_file(para('稿名') + complex_table + '<w:tbl>'
                                 + row(['方法', '分数']) + row(['A', '72']) + '</w:tbl>'))
        blocks = result['document']['manuscript']['paragraphs']
        self.assertEqual(blocks[-1]['locator']['table'], 2)
        self.assertTrue(any('表 1' in w for w in result['warnings']))
        self.assertNotIn('99%', ''.join(b['text'] for b in blocks))

    def test_post_table_caption_and_horizontal_merge_keep_the_word_order(self):
        merged = ('<w:tr><w:trPr><w:tblHeader/></w:trPr><w:tc><w:tcPr><w:gridSpan w:val="2"/>'
                  '</w:tcPr>' + para('准确率') + '</w:tc></w:tr>')
        grid = '<w:tbl>' + merged + row(['验证集', '测试集'], True) + row(['95%', '94%']) + '</w:tbl>'
        result = ingest_document('result.docx', word_file(para('标题') + grid + para('Table 8: Accuracy (%)')))
        _, table, caption = result['document']['manuscript']['paragraphs']
        self.assertEqual((table['table']['number'], table['table']['header_rows']), ('8', 2))
        self.assertEqual(table['table']['cells'][0][0], table['table']['cells'][0][1])
        self.assertEqual(table['locator']['caption_paragraph'], caption['locator']['paragraph'])
        self.assertEqual(caption['text'], 'Table 8: Accuracy (%)')

    def test_caption_between_two_tables_is_not_assigned_to_either(self):
        table = '<w:tbl>' + row(['A', 'B'], True) + row(['1', '2']) + '</w:tbl>'
        result = ingest_document('two.docx', word_file(para('稿名') + table + para('表 3　测试集', 'Caption') + table))
        blocks = result['document']['manuscript']['paragraphs']
        self.assertEqual([p['table']['caption'] for p in blocks if p.get('kind') == 'table'], ['', ''])
        self.assertEqual(blocks[2]['kind'], 'caption')

    def test_unreadable_empty_and_oversize_docs(self):
        for data, reason in [(b'not a docx', 'DOCX'), (word_file('<w:p/>'), '正文|文字|段落'),
                             (word_file('<w:p><w:r><w:drawing/></w:r></w:p>'), '正文|文字|段落'),
                             (word_file(para('文' * 100001)), '100000')]:
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                ingest_document('paper.docx', data)
