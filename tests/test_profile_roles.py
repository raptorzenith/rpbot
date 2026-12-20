import unittest

from bot import profile_roles_for_character


class ProfileRolesTests(unittest.TestCase):
    def test_selects_roles_from_profile_answers(self):
        roles, missing_fields = profile_roles_for_character(
            {
                "identity": (
                    "**Âge :** 17 ans\n"
                    "**Race :** Félin\n"
                    "**Sexe :** Male"
                )
            }
        )

        self.assertEqual(
            roles,
            ["Habitant", "Félin", "Male", "16-18 ans"],
        )
        self.assertEqual(missing_fields, [])

    def test_assigns_the_25_plus_role_starting_at_age_25(self):
        roles, missing_fields = profile_roles_for_character(
            {"identity": "**Âge :** 25\n**Race :** Reptile\n**Sexe :** Femelle"}
        )

        self.assertEqual(
            roles,
            ["Habitant", "Reptile", "Femelle", "25 ans +"],
        )
        self.assertEqual(missing_fields, [])

    def test_maps_numeric_ages_to_non_overlapping_ranges(self):
        for age, expected_role in (
            (12, "12-15 ans"),
            (15, "12-15 ans"),
            (16, "16-18 ans"),
            (18, "16-18 ans"),
            (19, "19-25 ans"),
            (24, "19-25 ans"),
            (25, "25 ans +"),
        ):
            with self.subTest(age=age):
                roles, _ = profile_roles_for_character(
                    {"identity": f"**Âge :** {age}"}
                )
                self.assertEqual(roles[-1], expected_role)

    def test_reports_unrecognized_or_missing_profile_fields(self):
        roles, missing_fields = profile_roles_for_character(
            {"identity": "**Âge :** 11\n**Race :** Dragon\n**Sexe :**"}
        )

        self.assertEqual(roles, ["Habitant"])
        self.assertEqual(missing_fields, ["Race", "Sexe", "Âge"])


if __name__ == "__main__":
    unittest.main()
