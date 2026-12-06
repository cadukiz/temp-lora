"""The model workflow: the steps that produce the one line of the card a model writes."""

# Names the whole set that produces the line: the prompt, the intent list, the checks
# and the request to the model. It is stored with each card and each model call (D31).
# w1 read the client's last messages. w2 reads the timeline of the number and the facts.
WORKFLOW_VERSION = "w2"
