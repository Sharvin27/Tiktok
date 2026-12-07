import Story from "@/components/story/Story";

export const metadata = { title: "ReelPulse · Walkthrough" };

export default function StoryPage() {
  return (
    <>
      <h1 className="story-h1">
        How a swipe becomes a <span className="grad-text">live insight</span>
        <span className="eyebrow">walkthrough · about a minute</span>
      </h1>
      <Story />
    </>
  );
}
