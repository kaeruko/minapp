import 'package:flutter/material.dart';

/// A compact return to Girls home, outside the embedded app's HTML surface.
class GirlsAppHomeButton extends StatelessWidget {
  const GirlsAppHomeButton({required this.onPressed, super.key});

  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    return Align(
      alignment: Alignment.centerLeft,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(10, 6, 10, 6),
        child: Material(
          color: const Color(0xFFFFFAFD),
          shape: const StadiumBorder(
            side: BorderSide(color: Color(0xFFE5C9D1)),
          ),
          elevation: 1,
          child: InkWell(
            key: const Key('girls-app-home'),
            customBorder: const StadiumBorder(),
            onTap: onPressed,
            child: const ConstrainedBox(
              constraints: BoxConstraints(minHeight: 32, minWidth: 72),
              child: Padding(
                padding: EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: <Widget>[
                    Icon(
                      Icons.chevron_left_rounded,
                      size: 17,
                      color: Color(0xFF604943),
                    ),
                    Text(
                      'ホーム',
                      style: TextStyle(
                        fontSize: 12,
                        color: Color(0xFF604943),
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
