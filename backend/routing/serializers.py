from rest_framework import serializers


class RouteAnalyzeRequestSerializer(serializers.Serializer):
    """Input payload for POST /api/v1/routes/analyze/."""

    origin = serializers.CharField(max_length=200, trim_whitespace=True)
    destination = serializers.CharField(max_length=200, trim_whitespace=True)
    departure_time = serializers.DateTimeField(required=False)
    load_weight_lb = serializers.FloatField(
        min_value=0.0,
        max_value=120_000.0,
        default=32_000.0,
    )
    sample_interval_miles = serializers.ChoiceField(
        choices=[10, 25, 50],
        default=25,
    )

    def validate(self, attrs: dict) -> dict:
        if attrs["origin"].lower() == attrs["destination"].lower():
            raise serializers.ValidationError("Origin and destination must differ.")
        return attrs
