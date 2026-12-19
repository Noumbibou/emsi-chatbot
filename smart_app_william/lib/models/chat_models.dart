import 'dart:typed_data';

class Source {
  final int page;
  final double score;
  final String text;

  Source({required this.page, required this.score, required this.text});

  factory Source.fromJson(Map<String, dynamic> json) => Source(
    page: json['page'] as int,
    score: (json['score'] as num).toDouble(),
    text: json['text'] as String,
  );
}

class ImageResult {
  final String file;
  final int page;
  final double score;
  final double rrfScore;
  final String context;
  final String url;

  ImageResult({
    required this.file,
    required this.page,
    required this.score,
    required this.rrfScore,
    required this.context,
    required this.url,
  });

  factory ImageResult.fromJson(Map<String, dynamic> json) => ImageResult(
    file: json['file'] as String,
    page: json['page'] as int,
    score: (json['score'] as num).toDouble(),
    rrfScore: (json['rrf_score'] as num?)?.toDouble() ?? 0.0,
    context: (json['context'] as String?) ?? '',
    url: json['url'] as String,
  );
}

class ChatMessage {
  String text;
  final bool isUser;
  bool isError;
  List<Source> sources;
  List<ImageResult> images;
  AgentStep? step;
  bool hadImage;
  bool hadAudio;
  Uint8List? userImageBytes;

  ChatMessage({
    required this.text,
    required this.isUser,
    this.isError = false,
    this.sources = const [],
    this.images = const [],
    this.step,
    this.hadImage = false,
    this.hadAudio = false,
    this.userImageBytes,
  });
}

class Conversation {
  final String id;
  final String title;
  final DateTime updatedAt;

  const Conversation({
    required this.id,
    required this.title,
    required this.updatedAt,
  });

  factory Conversation.fromJson(Map<String, dynamic> json) => Conversation(
    id: json['id'] as String,
    title: json['title'] as String,
    updatedAt: DateTime.parse(json['updated_at'] as String),
  );
}

ChatMessage chatMessageFromJson(Map<String, dynamic> json) {
  final metadata = json['metadata'] as Map<String, dynamic>? ?? const {};
  return ChatMessage(
    text: json['content'] as String,
    isUser: json['role'] == 'user',
    hadImage: metadata['has_image'] == true,
    hadAudio: metadata['has_audio'] == true,
    sources: (metadata['sources'] as List<dynamic>? ?? const [])
        .map((source) => Source.fromJson(source as Map<String, dynamic>))
        .toList(),
    images: (metadata['images'] as List<dynamic>? ?? const [])
        .map((image) => ImageResult.fromJson(image as Map<String, dynamic>))
        .toList(),
  );
}

class AgentStep {
  final String tool;
  final String status;

  const AgentStep({required this.tool, required this.status});
}

class ChatChunk {
  final String? token;
  final String? transcript;
  final List<Source>? sources;
  final List<ImageResult>? images;
  final AgentStep? step;

  const ChatChunk({
    this.token,
    this.transcript,
    this.sources,
    this.images,
    this.step,
  });
}
