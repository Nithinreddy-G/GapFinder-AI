import unittest

from quiz_service import (
    create_grounded_fallback_questions,
    difficulty_schedule,
    validate_generated_questions,
)


class QuizQualityTests(unittest.TestCase):
    def setUp(self):
        self.sources = [
            {
                "source_index": 0,
                "content": (
                    "Python is a high-level general-purpose programming language. "
                    "Functions are defined using the def keyword."
                ),
                "source": "python.pdf",
                "page": 2,
            },
            {
                "source_index": 1,
                "content": (
                    "The else block runs when no exception occurs. "
                    "The finally block runs whether or not an exception occurs."
                ),
                "source": "python.pdf",
                "page": 4,
            },
        ]

    def test_difficulty_balance(self):
        self.assertEqual(
            difficulty_schedule(5),
            ["Easy", "Easy", "Medium", "Medium", "Hard"],
        )

    def test_fallback_returns_cited_complete_questions(self):
        questions = create_grounded_fallback_questions(
            self.sources,
            "Python",
            2,
        )
        self.assertIsNotNone(questions)
        self.assertEqual(len(questions), 2)
        for question in questions:
            self.assertEqual(set(question["options"]), {"A", "B", "C", "D"})
            self.assertEqual(len(set(question["options"].values())), 4)
            self.assertTrue(question["source"])
            self.assertTrue(question["page"])
            self.assertIn(question["correct_answer"], {"A", "B", "C", "D"})

    def test_insufficient_material_returns_no_fallback(self):
        self.assertIsNone(
            create_grounded_fallback_questions(
                [{"source_index": 0, "content": "Short.", "source": "x.pdf", "page": 1}],
                "Python",
                2,
            )
        )

    def test_generated_output_validation_rejects_duplicates_and_placeholders(self):
        invalid = {
            "questions": [
                {
                    "question": "Which statement is supported by the uploaded material?",
                    "options": {
                        "A": "Python is a programming language.",
                        "B": "This statement is not provided.",
                        "C": "This statement is not provided.",
                        "D": "None of the above.",
                    },
                    "correct_answer": "A",
                    "explanation": "Supported by the source.",
                    "difficulty": "Easy",
                    "topic": "Python",
                    "source_index": 0,
                },
                {
                    "question": "Which statement is supported by the uploaded material?",
                    "options": {
                        "A": "Python is a programming language.",
                        "B": "Not provided.",
                        "C": "Not provided.",
                        "D": "Not provided.",
                    },
                    "correct_answer": "A",
                    "explanation": "Supported by the source.",
                    "difficulty": "Easy",
                    "topic": "Python",
                    "source_index": 0,
                },
            ]
        }
        self.assertIsNone(
            validate_generated_questions(invalid, 2, self.sources)
        )


if __name__ == "__main__":
    unittest.main()
