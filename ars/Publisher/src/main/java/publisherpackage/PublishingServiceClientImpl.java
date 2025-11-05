package publisherpackage;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonMappingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import lombok.Getter;
import org.eclipse.paho.client.mqttv3.MqttException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import javax.xml.parsers.ParserConfigurationException;
import javax.xml.transform.TransformerException;

@Service
public class PublishingServiceClientImpl implements PublishingServiceClient {
    private static final Logger logger = LoggerFactory.getLogger(PublishingServiceClientImpl.class);

    private final MqttService mqttService;
    private final JsonToXesMapper jsonToXesMapper;
    private final ObjectMapper objectMapper;

    private final String topicUnambiguousEvents;

    public PublishingServiceClientImpl(MqttService mqttService,
                                       JsonToXesMapper jsonToXesMapper,
                                       ObjectMapper objectMapper,
                                       ConfigLoader config) {
        this.mqttService = mqttService;
        this.jsonToXesMapper = jsonToXesMapper;
        this.objectMapper = objectMapper;
        this.topicUnambiguousEvents = config.get("publisher.topicUnambiguousEvent");

    }

    /**
     * Checks if the ambiguity got resolved by the ML model
     * If yes: Constructs the xml event and publishes it to the MQTT broker
     * If no: Publishes the ambiguous events to the MQTT broker on a different topic
     *
     * @param activity ML output from the ML model
     * @param ambiguousJsonEvents JSON string containing ambiguous events
     */
    @Override
    public void publishResolvedAmbiguousEvent(String activity, String ambiguousJsonEvents) {

        try {
            // get the list of ambiguous events
            JsonNode eventsRoot = objectMapper.readTree(ambiguousJsonEvents);
            ArrayNode ambiguousEvents = (ArrayNode) eventsRoot.get("events");

            logger.info("Ambiguity resolved. Top class: " + activity);
            // generate final xes event with resolved ambiguity label (activity)
            ObjectNode resolvedEvent = createResolvedEvent(activity, ambiguousEvents);
            String xesEvent = jsonToXesMapper.convertJsonToXes(resolvedEvent.toString());

            // finally publish the resolved event to the events topic
            mqttService.publish(topicUnambiguousEvents, xesEvent);

        } catch (Exception e) {
            logger.error("Error processing ML output: " + e.getMessage());
            throw new RuntimeException("Failed to process ML output", e);
        }
    }

    @Override
    public void publishUnresolvedAmbiguousEvents(String ambiguousEvents) {
        try{
            JsonNode eventsRoot = objectMapper.readTree(ambiguousEvents);
            ArrayNode ambiguousEventsArray = (ArrayNode) eventsRoot.get("events");

            handleUnresolvedAmbiguity(ambiguousEventsArray);

            logger.info("Ambiguity not resolved. Manual intervention needed for events flagged as ambiguous.");

        } catch (JsonMappingException e) {
            throw new RuntimeException(e);
        } catch (JsonProcessingException e) {
            throw new RuntimeException(e);
        }

    }

    private void handleUnresolvedAmbiguity(ArrayNode ambiguousEvents) {
        logger.info("Publishing ambiguous events with ambiguity flag to events topic: " + topicUnambiguousEvents);
        ambiguousEvents.forEach(event -> {
            logger.info(event.toString());
            // Add a flag to each ambiguous event
            if (event instanceof ObjectNode) {
                ((ObjectNode) event).put("ambiguous", true);
                try {
                    String xesEvent = jsonToXesMapper.convertJsonToXes(event.toString());
                    mqttService.publish(topicUnambiguousEvents, xesEvent);
                } catch (ParserConfigurationException | JsonProcessingException | TransformerException e) {
                    logger.error("Error converting ambiguous event to XES: " + e.getMessage());
                    throw new RuntimeException(e);
                } catch (MqttException e) {
                    logger.error("Error publishing ambiguous event to MQTT: " + e.getMessage());
                    throw new RuntimeException(e);
                }
            }
        });
    }
    private ObjectNode createResolvedEvent(String topClass, ArrayNode ambiguousEvents) {
        ObjectNode resolvedEvent = objectMapper.createObjectNode();
        resolvedEvent.put("concept:name", topClass);

        JsonNode firstEvent = ambiguousEvents.get(0);
        firstEvent.fields().forEachRemaining(entry -> {
            if (!entry.getKey().equals("concept:name")) {
                resolvedEvent.set(entry.getKey(), entry.getValue());
            }
        });
        resolvedEvent.put("ambiguous", false);
        return resolvedEvent;
    }

    /**
     * Constructs the xml event from the JSON string and publishes it to the MQTT broker
     *
     * @param unambEvent the unambiguous event in JSON format
     */
    @Override
    public void publishUnambiguousEvent(String unambEvent) throws MqttException {

        try {
            // get the unambiguous event
            JsonNode root = objectMapper.readTree(unambEvent);
            JsonNode eventsNode = root.get("events");
            String eventsAsString = eventsNode.toString();

            // convert the JSON event to XES format
            String xesEvent = jsonToXesMapper.convertJsonToXes(eventsAsString);
            logger.info("Publishing unambiguous event: " + xesEvent);
            mqttService.publish(topicUnambiguousEvents, xesEvent);
        } catch (Exception e) {
            logger.error("Error publishing unambiguous event: " + e.getMessage());
            throw new RuntimeException("Failed to publish unambiguous event", e);
        }
    }
}