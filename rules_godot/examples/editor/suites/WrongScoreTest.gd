extends GdUnitTestSuite

func test_score() -> void:
	assert_int(ExampleScore.total()).is_equal(99)
