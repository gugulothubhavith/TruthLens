"""Render the evidence method with Manim Community 0.19.0, without LaTeX."""

from manim import (
    DOWN, UP, Arrow, FadeIn, FadeOut, RoundedRectangle, Scene,
    Text, VGroup, rgb_to_color,
)


class EvidenceTrail(Scene):
    def construct(self):
        self.camera.background_color = "#171123"
        ink = "#FAF7FF"
        muted = "#D1C5DF"
        purple = "#CAB4FF"
        green = "#9DE8D0"

        def text(value, size, color=ink):
            return Text(value, font="Segoe UI", font_size=size, color=color)

        def card(title, subtitle):
            box = RoundedRectangle(
                width=3.55, height=1.45, corner_radius=0.22,
                stroke_color=purple, stroke_width=1.6,
                fill_color=rgb_to_color((0.16, 0.11, 0.23)), fill_opacity=1,
            )
            labels = VGroup(text(title, 29), text(subtitle, 20, muted))
            labels.arrange(DOWN, buff=0.15).move_to(box)
            return VGroup(box, labels)

        heading = text("How evidence becomes a report", 47).to_edge(UP, buff=0.65)
        question = card("Claim", "What can be checked?")
        gather = card("Search", "Which sources address it?")
        compare = card("Compare", "What do the sources say?")
        report = card("Report", "What can we conclude?")
        VGroup(question, gather, report, compare).arrange_in_grid(rows=2, cols=2, buff=(1.32, 0.75))
        steps = [
            Arrow(question.get_right(), gather.get_left(), buff=0.12, color=purple),
            Arrow(gather.get_bottom(), compare.get_top(), buff=0.12, color=purple),
            Arrow(compare.get_left(), report.get_right(), buff=0.12, color=purple),
        ]
        caption = text("A claim identifies the statement the system will investigate.", 23, muted)
        caption.to_edge(DOWN, buff=0.65)
        self.add(heading)
        self.play(FadeIn(question, shift=0.16 * UP), FadeIn(caption), run_time=0.55)
        self.wait(2.25)
        phases = [
            (gather, "Search retrieves candidate sources. Relevance must still be checked."),
            (compare, "Compare independent sources and keep conflicting evidence visible."),
            (report, "A report cites its evidence and can leave a claim unverified."),
        ]
        for (item, line), arrow in zip(phases, steps):
            next_caption = text(line, 23, green if item is report else muted)
            next_caption.move_to(caption)
            self.play(FadeIn(item, shift=0.13 * UP), FadeIn(arrow),
                      FadeOut(caption), FadeIn(next_caption), run_time=0.55)
            caption = next_caption
            self.wait(2.5)
        self.wait(1.1)

