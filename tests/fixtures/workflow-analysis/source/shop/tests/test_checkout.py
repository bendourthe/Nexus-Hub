import unittest

from shop import auth, checkout, store


class CheckoutTests(unittest.TestCase):
    def setUp(self) -> None:
        store.reset()

    def test_repeat_key_charges_once(self) -> None:
        me = {"role": "customer", "id": "c1"}
        checkout.checkout(me, "c1", "o1", 500, "k1")
        checkout.checkout(me, "c1", "o1", 500, "k1")
        self.assertEqual(len(store.CHARGES), 1)

    def test_other_caller_denied(self) -> None:
        with self.assertRaises(auth.Denied):
            checkout.checkout({"role": "customer", "id": "c2"}, "c1", "o1", 500, "k1")
        self.assertEqual(store.CHARGES, [])


if __name__ == "__main__":
    unittest.main()
