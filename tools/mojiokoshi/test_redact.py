"""python -m unittest で実行。例はすべて架空。"""
import unittest

import redact as R


def out(*texts, **kw):
    return [R.apply(r) for r in R.redact(list(texts), **kw)]


class Redact(unittest.TestCase):
    def test_names_masked_everywhere_with_same_number(self):
        a, b = out("進行は山田太郎です。", "山田さんの案、山田の意見")
        self.assertEqual(a, "進行は[氏名1]です。")
        self.assertEqual(b, "[氏名1]さんの案、[氏名1]の意見")

    def test_same_surname_two_people_not_merged(self):
        a, _ = out("山田太郎と、山田花子。", "山田さん")
        self.assertEqual(a, "[氏名1]と、[氏名2]。")

    def test_contacts(self):
        for t in ("090-1234-5678", "〇九〇一二三四五六七八", "a.b@example.com", "hanako.suzuki.com", "東京都世田谷区桜丘三丁目五番地"):
            self.assertRegex(out(t)[0], r"^\[[^\]]+\]$")

    def test_ordinary_words_kept(self):
        for t in ("皆さん、お母さん、お子さん、阿弥陀様", "15,000,000円で2,000人", "2026-12-25に林間学校"):
            self.assertEqual(out(t)[0], t)

    def test_user_words_and_allow(self):
        self.assertEqual(out("能登とのと", words="能登、のと")[0], "[伏せ字1]と[伏せ字1]")
        self.assertEqual(out("佐藤さん", allow=["佐藤"])[0], "佐藤さん")

    def test_flags(self):
        f = [r["flags"] for r in R.redact(["喘息の持病", "それでゆうたくんが", "林です", "晴れです"])]
        self.assertEqual([bool(x) for x in f], [True, True, True, False])


if __name__ == "__main__":
    unittest.main()
