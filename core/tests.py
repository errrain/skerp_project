from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse


class LoginRequiredTests(TestCase):
    """LoginRequiredMiddleware: 로그인 화면 외에는 모두 로그인 필요."""

    # 앱별 대표 화면 (예전에 login_required 가 없던 앱 위주)
    PROTECTED = [
        "/dashboard/",
        "/master/company/",
        "/mastercode/codegroups/",
        "/product/",
        "/chemical/",
        "/nonferrous/",
        "/submaterial/",
        "/spec/",
        "/rack/",
        "/qualityitems/group/",
        "/injection/",
        "/sales/order/",
        "/quality/incoming/",
        "/production/finish/",
        "/purchase/orders/",
        "/mis/trace/",
    ]

    def test_login_page_is_public(self):
        resp = self.client.get(reverse("login"))
        self.assertEqual(resp.status_code, 200)

    def test_anonymous_is_redirected_to_login(self):
        login_url = reverse("login")
        for path in self.PROTECTED:
            with self.subTest(path=path):
                resp = self.client.get(path)
                self.assertEqual(resp.status_code, 302)
                self.assertTrue(resp["Location"].startswith(f"{login_url}?next="), resp["Location"])

    def test_logged_in_user_can_open_dashboard(self):
        user = get_user_model().objects.create_user(
            username="tester", password="pw-for-tests", full_name="테스터", department="QA"
        )
        self.client.force_login(user)
        self.assertEqual(self.client.get("/dashboard/").status_code, 200)


class ConfirmDeleteTemplateTests(TestCase):
    """삭제 확인 화면은 공용 partial 을 쓰고 POST 폼을 보여준다."""

    CASES = [
        ("product/product_confirm_delete.html", "product", "/product/"),
        ("chemical/chemical_confirm_delete.html", "chemical", "/chemical/"),
        ("nonferrous/nonferrous_confirm_delete.html", "nonferrous", "/nonferrous/"),
        ("injection/injection_confirm_delete.html", "object", "/injection/"),
    ]

    def test_confirm_delete_pages(self):
        user = get_user_model()(username="viewer")
        for template, key, list_url in self.CASES:
            with self.subTest(template=template):
                html = render_to_string(template, {key: "삭제대상", "user": user})
                self.assertIn("삭제대상", html)
                self.assertIn('method="post"', html)
                self.assertIn(f'href="{list_url}"', html)
                self.assertNotIn("등록/수정", html)


class DeleteRequiresPostTests(TestCase):
    """삭제는 POST 로만. GET 으로 주소를 열기만 해서는 지워지지 않아야 한다."""

    # (URL name, 인자 없이 reverse 할 수 없는 것은 pk=999999 로) — GET 은 405 여야 함
    DELETE_URLS = [
        ("master:company_delete", [999999]),
        ("master:warehouse_delete", [999999]),
        ("equipment:equipment_delete", [999999]),
        ("mastercode:codegroup_delete", [999999]),
        ("mastercode:codedetail_delete", [999999]),
        ("process:process_delete", [999999]),
        ("process:process_file_delete", [999999, 999999]),
        ("qualityitems:group_delete", [999999]),
        ("qualityitems:item_delete", [999999]),
        ("sales:order_delete", [999999]),
        ("spec:spec_delete", [999999]),
        ("submaterial:submaterial_delete", [999999]),
        ("userinfo:user_delete", [999999]),
        ("vendor:vendor_delete", [999999]),
    ]

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="deleter", password="pw-for-tests", full_name="삭제테스트", department="QA"
        )
        self.client.force_login(self.user)

    def test_get_is_rejected_for_every_delete_view(self):
        for name, args in self.DELETE_URLS:
            with self.subTest(url=name):
                self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 405)

    def test_company_get_keeps_row_and_post_deletes(self):
        from master.models import CompanyInfo
        company = CompanyInfo.objects.create(
            biz_number="000-00-00000", name="테스트", ceo_name="대표", biz_type="제조",
            biz_item="도금", address="주소", phone="000-0000-0000",
        )
        url = reverse("master:company_delete", args=[company.pk])
        self.client.get(url)
        self.assertTrue(CompanyInfo.objects.filter(pk=company.pk).exists())
        self.client.post(url)
        self.assertFalse(CompanyInfo.objects.filter(pk=company.pk).exists())


class ProcessFileFormsTests(TestCase):
    """공정 폼의 파일 이력 비고 수정/삭제는 공정 폼과 분리된 자기 폼으로 제출되어야 한다."""

    def setUp(self):
        import tempfile
        from django.core.files.base import ContentFile
        from django.test import override_settings
        from process.models import Process, ProcessFile

        self._media = override_settings(MEDIA_ROOT=tempfile.mkdtemp())
        self._media.enable()
        self.addCleanup(self._media.disable)

        user = get_user_model().objects.create_user(
            username="proc", password="pw-for-tests", full_name="공정", department="QA"
        )
        self.client.force_login(user)
        self.process = Process.objects.create(name="테스트공정")
        self.pf = ProcessFile(process=self.process, note="원래 비고", created_by="proc")
        self.pf.file.save("std.txt", ContentFile(b"x"), save=True)

    def test_note_and_delete_have_their_own_forms(self):
        import re
        html = self.client.get(reverse("process:process_edit", args=[self.process.pk])).content.decode()
        # 중첩 form 없음: 열린 form 수가 닫기 전에 2 이상이 되지 않아야 한다
        depth = 0
        for tag in re.findall(r"<form\b|</form>", html):
            depth += 1 if tag == "<form" else -1
            self.assertLessEqual(depth, 1, "nested <form> found")
        note_id, del_id = f"file-note-{self.pf.pk}", f"file-del-{self.pf.pk}"
        self.assertIn(f'id="{note_id}"', html)
        self.assertIn(f'id="{del_id}"', html)
        self.assertRegex(html, rf'<input[^>]*name="note"[^>]*form="{note_id}"')
        self.assertRegex(html, rf'<button[^>]*form="{del_id}"')

    def test_note_update_and_delete_posts(self):
        from process.models import ProcessFile
        upd = reverse("process:process_file_update", args=[self.process.pk, self.pf.pk])
        self.client.post(upd, {"note": "새 비고"})
        self.pf.refresh_from_db()
        self.assertEqual(self.pf.note, "새 비고")

        dele = reverse("process:process_file_delete", args=[self.process.pk, self.pf.pk])
        self.assertEqual(self.client.get(dele).status_code, 405)
        self.client.post(dele)
        self.assertFalse(ProcessFile.objects.filter(pk=self.pf.pk).exists())
