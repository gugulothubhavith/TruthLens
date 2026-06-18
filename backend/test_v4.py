"""
End-to-end test for Deep Research v4.0
"""
import asyncio
import sys
import json
import time

sys.path.insert(0, ".")

async def test():
    from utils.deep_research_agent import run_deep_research_stream
    
    claim = "Drinking petrol cures all diseases."
    print(f"Testing claim: {claim}")
    print("=" * 70)
    
    start = time.time()
    report = None
    
    async for event in run_deep_research_stream(claim):
        etype = event.get("type", "")
        
        if etype == "status":
            print(f"  [STATUS] {event.get('message')}")
        elif etype == "iteration_start":
            print(f"\n  [LOOP] ITERATION {event['iteration']}/{event['max_iterations']}: {event['message']}")
        elif etype == "agent_status":
            agent = event.get("agent", "?")
            status = event.get("status", "?")
            msg = event.get("message", "")
            icon = "[OK]" if status == "complete" else "[..]"
            print(f"  {icon} [{agent}] {msg}")
        elif etype == "critic_evaluation":
            print(f"  [CRITIC] {event['decision']} -- {event['reason']}")
            if event.get("gaps"):
                for gap in event["gaps"]:
                    print(f"     GAP: {gap}")
        elif etype == "complete":
            report = event["report"]
    
    elapsed = time.time() - start
    
    if report:
        print("\n" + "=" * 70)
        print("FINAL REPORT")
        print("=" * 70)
        print(f"  Verdict:     {report.get('verdict')}")
        print(f"  Confidence:  {report.get('confidence')}/100")
        print(f"  Level:       {report.get('confidence_level')}")
        print(f"  Iterations:  {report.get('iterations')}")
        print(f"  RAG Used:    {report.get('rag_used')}")
        print(f"  Citations:   {len(report.get('citations', []))}")
        print(f"  Vision:      {len(report.get('vision_analysis', []))} charts")
        print(f"  Supports:    {report.get('support_count')}")
        print(f"  Contradicts: {report.get('contradict_count')}")
        print(f"  Sources:     {report.get('sources_searched')} searched, {report.get('sources_analyzed')} analyzed")
        print(f"  Time:        {elapsed:.1f}s")
        print(f"\n  Summary: {report.get('verdict_summary', '')[:300]}")
        
        if report.get("citations"):
            print(f"\n  Citations:")
            for c in report["citations"][:5]:
                print(f"    [{c['id']}] {c['domain']} ({c['stance']}) - {c['quote'][:80]}...")
        
        if report.get("critic_feedback"):
            print(f"\n  Critic Feedback:")
            for fb in report["critic_feedback"]:
                print(f"    -> {fb[:100]}")
    else:
        print("ERROR: No report generated!")

if __name__ == "__main__":
    asyncio.run(test())
