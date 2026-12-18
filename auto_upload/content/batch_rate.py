"""One monotonic budget per SKU, shared by draft and repair passes."""
import asyncio
import time

from auto_upload.content.gemini_content import Rate


class BudgetExpired(Exception):
    def __init__(self):
        super().__init__("Đã hết ngân sách 120 giây của bài")


class BatchRate(Rate):
    limit=120.0
    reserve=1.5

    def __init__(self,rpm=10):
        super().__init__(rpm)
        self.loop=asyncio.new_event_loop()
        self.begin()

    def begin(self,spent=0):
        self.started=time.monotonic()-max(0,spent)

    def spent(self):
        return time.monotonic()-self.started

    def remaining(self):
        remaining=self.limit-self.reserve-self.spent()
        if remaining<0.1:
            raise BudgetExpired()
        return remaining

    def sleep(self,delay):
        if delay>=self.remaining():
            raise BudgetExpired()
        if delay>0:time.sleep(delay)

    def wait(self):
        self.sleep(max(0,self.next-time.monotonic()))
        self.next=time.monotonic()+self.seconds

    def request(self,client,model,parts,config,stage,stream):
        seconds=min({"template":15,"patch":20,"supplement":20,"verify":20}.get(stage,45),self.remaining())
        async def collect():
            kwargs=dict(model=model,contents=parts,config=config)
            if not stream:
                return [await client.aio.models.generate_content(**kwargs)]
            chunks=await client.aio.models.generate_content_stream(**kwargs)
            return [chunk async for chunk in chunks]
        # Bound the whole stream, including intervals between partial chunks.
        return self.loop.run_until_complete(asyncio.wait_for(collect(),seconds))

    def close(self,client):
        try:
            if client:self.loop.run_until_complete(client.aio.aclose())
            self.loop.run_until_complete(self.loop.shutdown_asyncgens())
        finally:
            self.loop.close()
