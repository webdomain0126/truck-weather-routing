from django.test import SimpleTestCase

from routing.geo import build_track, checkpoints, corridor_grid, haversine_mi, side_point


class Distances(SimpleTestCase):
    def test_one_degree_of_latitude_is_about_69_miles(self):
        self.assertAlmostEqual(haversine_mi((0, 0), (0, 1)), 69.09, places=1)


def straight_track():
    # A line going north, about 69 miles per point, driven in 3 steps.
    coords = [(0.0, float(i)) for i in range(4)]
    steps = [(0, 1, 3600.0), (1, 3, 3600.0)]  # 1 h, then 2 points in 1 h (faster)
    return build_track(coords, steps)


class Tracks(SimpleTestCase):
    def test_time_follows_each_steps_speed(self):
        track = straight_track()
        self.assertEqual(track.seconds[1], 3600.0)
        self.assertAlmostEqual(track.seconds[2], 5400.0)
        self.assertAlmostEqual(track.seconds[3], 7200.0)

    def test_position_and_time_between_points(self):
        track = straight_track()
        point, seconds = track.at_mile(track.miles[1] / 2)
        self.assertAlmostEqual(point[1], 0.5)
        self.assertAlmostEqual(seconds, 1800.0)


class Checkpoints(SimpleTestCase):
    def test_every_n_miles_plus_the_end(self):
        track = straight_track()  # about 207 miles
        samples = checkpoints(track, 50)
        self.assertEqual([round(s.mile) for s in samples], [0, 50, 100, 150, 200, 207])

    def test_the_stretches_add_up_to_the_whole_route(self):
        track = straight_track()
        for every in (10, 25, 50):
            samples = checkpoints(track, every)
            self.assertAlmostEqual(sum(s.covers_mi for s in samples), track.total_miles)
            self.assertEqual(samples[-1].covers_mi, 0)

    def test_eta_grows_along_the_route(self):
        samples = checkpoints(straight_track(), 25)
        times = [s.seconds for s in samples]
        self.assertEqual(times, sorted(times))
        self.assertAlmostEqual(times[-1], 7200.0)


class SidePoints(SimpleTestCase):
    def test_left_and_right_of_the_middle(self):
        # Going north: left is west (smaller longitude), right is east.
        left = side_point((0, 0), (0, 2), 0.25)
        right = side_point((0, 0), (0, 2), -0.25)
        self.assertAlmostEqual(left[1], 1.0)
        self.assertLess(left[0], 0)
        self.assertGreater(right[0], 0)
        self.assertAlmostEqual(haversine_mi((0, 1), left), 0.5 * 69.09, delta=1)


class Corridor(SimpleTestCase):
    def test_only_points_near_the_route(self):
        line = [(0.0, float(i) / 10) for i in range(30)]
        grid = corridor_grid([line], spacing_mi=10, width_mi=15)
        self.assertGreater(len(grid), 0)
        for p in grid:
            self.assertLessEqual(min(haversine_mi(p, q) for q in line), 15.01)
