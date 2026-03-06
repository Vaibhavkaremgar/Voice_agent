import livekit
import livekit.api
import inspect

print("LiveKit version:", getattr(livekit, "__version__", "unknown"))

print("\nContents of livekit.api:")
print(dir(livekit.api))

print("\nFile location of livekit.api:")
print(inspect.getfile(livekit.api))
